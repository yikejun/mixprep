"""Audio content recognition powered by PANNs with optional CLAP fallback."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Protocol


MIXPREP_ROLES = frozenset(
    {
        "drums",
        "bass",
        "guitar",
        "vocals",
        "lead_vocal",
        "backing_vocal",
        "strings",
        "woodwinds",
        "chinese_folk",
        "world_folk",
        "brass",
        "percussion",
        "piano",
        "harpsichord",
        "keys",
        "synth_pad",
        "synth_keys",
        "synth_bass",
        "synth_fx",
        "rise_hit",
        "main_pair",
        "solo",
        "rhythm_guitar",
        "lead_guitar",
        "electric_guitar",
        "acoustic_guitar",
        "other",
    }
)
SYNTH_ROLES = frozenset({"keys", "synth_pad", "synth_keys", "synth_bass", "synth_fx", "rise_hit"})
GUITAR_ROLES = frozenset({"guitar", "rhythm_guitar", "lead_guitar", "electric_guitar", "acoustic_guitar"})
DEFAULT_CONFIDENCE_THRESHOLD = 0.35
DEFAULT_TOP_K = 5
DEFAULT_SAMPLE_RATE = 32000
DEFAULT_MIN_AUDIO_SECONDS = 10.0
DEFAULT_FAST_ANALYSIS_SECONDS = 30.0
DEFAULT_FAST_SCAN_HOP_SECONDS = 5.0
PANNS_CHECKPOINT_ENV = "MIXPREP_PANNS_CHECKPOINT"
MIN_PANNS_CHECKPOINT_BYTES = 300_000_000
DEFAULT_CLAP_QUERIES: Mapping[str, tuple[str, ...]] = {
    "strings": ("violin", "viola", "cello", "string section", "orchestral strings"),
    "bass": ("bass guitar", "electric bass", "double bass"),
    "guitar": ("electric guitar", "acoustic guitar", "plucked guitar"),
    "rhythm_guitar": ("strummed rhythm guitar", "guitar chord strumming"),
    "lead_guitar": ("lead guitar melody", "single note guitar line"),
    "electric_guitar": ("electric guitar", "distorted electric guitar"),
    "acoustic_guitar": ("acoustic guitar", "steel string acoustic guitar"),
    "vocals": ("singing voice", "spoken voice", "vocal music"),
    "lead_vocal": ("lead vocal", "solo singer", "main vocal performance"),
    "backing_vocal": ("backing vocals", "background vocals", "vocal harmony stack"),
    "piano": ("piano", "electric piano"),
    "harpsichord": ("harpsichord", "cembalo", "clavecin"),
    "keys": ("keyboard", "organ", "synthesizer"),
    "woodwinds": ("flute", "clarinet", "oboe", "woodwind section"),
    "chinese_folk": ("dizi", "erhu", "pipa", "guzheng", "yangqin", "suona", "sheng", "xiao", "zhongruan"),
    "world_folk": ("sitar", "tambura", "didgeridoo", "kalimba", "shakuhachi", "koto"),
    "brass": ("trumpet", "trombone", "french horn", "brass section"),
    "percussion": ("orchestral percussion", "timpani", "tambourine"),
    "synth_pad": ("synth pad", "ambient sustained synthesizer"),
    "synth_keys": ("synth keys", "keyboard synthesizer chords"),
    "synth_bass": ("synth bass", "low electronic bass synthesizer"),
    "synth_fx": ("synth sound effect", "electronic noise effect", "sound design effect"),
    "rise_hit": ("riser transition", "impact hit", "cinematic rise and hit", "uplifter downlifter", "whoosh impact"),
    "drums": ("drum kit", "snare drum", "bass drum", "hi-hat", "cymbal"),
}


@dataclass(frozen=True)
class AudioPrediction:
    """One model label and its confidence."""

    label: str
    confidence: float


@dataclass(frozen=True)
class AudioContentResult:
    """Final content classification for one source audio file."""

    path: Path
    detected_instrument: str
    confidence: float
    suggested_filename: str
    top_predictions: tuple[AudioPrediction, ...]
    source: str


@dataclass(frozen=True)
class AudioFeatures:
    """Lightweight audio descriptors used to refine broad PANNs labels."""

    spectral_centroid_hz: float
    onset_strength_mean: float
    onset_density: float
    rms_energy_mean: float
    rms_sustain_ratio: float
    zero_crossing_rate_mean: float
    envelope_variation: float
    duration_seconds: float
    low_frequency_energy_ratio: float = 0.0
    spectral_flatness_mean: float = 0.0
    harmonic_ratio: float = 0.0


class PannsBackend(Protocol):
    """Minimal interface used by the classifier for PANNs inference."""

    def predict(self, path: Path, *, top_k: int, sample_rate: int) -> Sequence[AudioPrediction]:
        """Return ranked AudioSet predictions for an audio file."""


class ClapBackend(Protocol):
    """Minimal CLAP text-query fallback interface."""

    def query(
        self,
        path: Path,
        candidates: Mapping[str, Sequence[str]],
    ) -> AudioPrediction | None:
        """Return the best matching text query label, if available."""


class AudioFeatureAnalyzer(Protocol):
    """Feature extraction interface for second-pass role heuristics."""

    def analyze(self, path: Path, *, sample_rate: int) -> AudioFeatures | None:
        """Return audio descriptors, or None when features cannot be extracted."""


class AudioClassifierError(RuntimeError):
    """Raised when audio content classification cannot run."""


class AudioContentClassifier:
    """Classify audio files into MixPrep roles using PANNs and optional CLAP."""

    def __init__(
        self,
        *,
        panns_backend: PannsBackend | None = None,
        clap_backend: ClapBackend | None = None,
        label_mapping: Mapping[str, str] | None = None,
        label_mapping_path: str | Path | None = None,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        top_k: int = DEFAULT_TOP_K,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        clap_queries: Mapping[str, Sequence[str]] | None = None,
        feature_analyzer: AudioFeatureAnalyzer | None = None,
        enable_feature_heuristics: bool = True,
        analysis_mode: str = "full",
        fast_window_seconds: float = DEFAULT_FAST_ANALYSIS_SECONDS,
        fast_scan_hop_seconds: float = DEFAULT_FAST_SCAN_HOP_SECONDS,
    ) -> None:
        normalized_analysis_mode = _normalize_analysis_mode(analysis_mode)
        self.panns_backend = panns_backend or _PannsInferenceBackend(
            analysis_mode=normalized_analysis_mode,
            fast_window_seconds=fast_window_seconds,
            fast_scan_hop_seconds=fast_scan_hop_seconds,
        )
        self.clap_backend = clap_backend
        self.label_mapping = _normalize_label_mapping(
            label_mapping if label_mapping is not None else load_label_mapping(label_mapping_path)
        )
        self.confidence_threshold = confidence_threshold
        self.top_k = top_k
        self.sample_rate = sample_rate
        self.clap_queries = clap_queries or DEFAULT_CLAP_QUERIES
        self.feature_analyzer = feature_analyzer or _LibrosaFeatureAnalyzer(
            analysis_mode=normalized_analysis_mode,
            fast_window_seconds=fast_window_seconds,
            fast_scan_hop_seconds=fast_scan_hop_seconds,
        )
        self.enable_feature_heuristics = enable_feature_heuristics
        self.analysis_mode = normalized_analysis_mode

    def classify_file(self, path: str | Path) -> AudioContentResult:
        """Classify one audio file and return its role, confidence, and suggested name."""
        audio_path = Path(path)
        predictions = tuple(self.panns_backend.predict(audio_path, top_k=self.top_k, sample_rate=self.sample_rate))
        role, confidence = self._role_from_predictions(predictions)
        source = "panns"
        role = self._refined_role(audio_path, predictions, role)

        if confidence < self.confidence_threshold:
            fallback = self._query_clap(audio_path)
            if fallback is not None and fallback.confidence > confidence:
                mapped = self._role_for_label(fallback.label)
                if mapped is not None:
                    role = mapped
                    confidence = fallback.confidence
                    source = "clap"
                    role = self._refined_role(audio_path, predictions, role)

        if role not in MIXPREP_ROLES:
            role = "other"

        return AudioContentResult(
            path=audio_path,
            detected_instrument=role,
            confidence=confidence,
            suggested_filename=suggest_filename(audio_path, role),
            top_predictions=predictions,
            source=source,
        )

    def classify_files(self, paths: Sequence[str | Path]) -> list[AudioContentResult]:
        """Classify multiple files in order."""
        return [self.classify_file(path) for path in paths]

    def _role_from_predictions(self, predictions: Sequence[AudioPrediction]) -> tuple[str, float]:
        for prediction in predictions:
            role = self._role_for_label(prediction.label)
            if role is not None:
                return role, float(prediction.confidence)
        if predictions:
            return "other", float(predictions[0].confidence)
        return "other", 0.0

    def _role_for_label(self, label: str) -> str | None:
        normalized = _normalize_label(label)
        if normalized in MIXPREP_ROLES:
            return normalized
        return self.label_mapping.get(normalized)

    def _query_clap(self, path: Path) -> AudioPrediction | None:
        if self.clap_backend is None:
            return None
        return self.clap_backend.query(path, self.clap_queries)

    def _refined_role(self, path: Path, predictions: Sequence[AudioPrediction], role: str) -> str:
        if not self.enable_feature_heuristics:
            return role

        labels = {_normalize_label(prediction.label) for prediction in predictions}
        if "strum" in labels:
            return "rhythm_guitar"
        if "electric guitar" in labels:
            return "electric_guitar"
        if "acoustic guitar" in labels:
            return "acoustic_guitar"
        role_confidence = _confidence_for_role(predictions, role, self.label_mapping)
        if role in {"strings", "bass", "vocals"} and _is_moderate_confidence(role_confidence):
            features = self.feature_analyzer.analyze(path, sample_rate=self.sample_rate)
            if features is None:
                return role
            if role in {"strings", "bass"}:
                return _refine_bass_role(features, labels, role)
            return _refine_vocal_role(features)

        if role not in SYNTH_ROLES | GUITAR_ROLES:
            return role
        if role == "keys" and "synthesizer" not in labels:
            return role
        if role not in {"keys", "guitar"}:
            return role

        features = self.feature_analyzer.analyze(path, sample_rate=self.sample_rate)
        if features is None:
            return role
        if role == "keys" and "synthesizer" in labels:
            return _refine_synth_role(features)
        if role == "guitar":
            return _refine_guitar_role(features)
        return role


def classify_audio_file(
    path: str | Path,
    *,
    panns_backend: PannsBackend | None = None,
    clap_backend: ClapBackend | None = None,
    label_mapping_path: str | Path | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    analysis_mode: str = "full",
) -> AudioContentResult:
    """Convenience wrapper for classifying one audio file."""
    classifier = AudioContentClassifier(
        panns_backend=panns_backend,
        clap_backend=clap_backend,
        label_mapping_path=label_mapping_path,
        confidence_threshold=confidence_threshold,
        analysis_mode=analysis_mode,
    )
    return classifier.classify_file(path)


def classify_audio_files(
    paths: Sequence[str | Path],
    *,
    panns_backend: PannsBackend | None = None,
    clap_backend: ClapBackend | None = None,
    label_mapping_path: str | Path | None = None,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    analysis_mode: str = "full",
) -> list[AudioContentResult]:
    """Convenience wrapper for classifying multiple audio files."""
    classifier = AudioContentClassifier(
        panns_backend=panns_backend,
        clap_backend=clap_backend,
        label_mapping_path=label_mapping_path,
        confidence_threshold=confidence_threshold,
        analysis_mode=analysis_mode,
    )
    return classifier.classify_files(paths)


def load_label_mapping(path: str | Path | None = None) -> dict[str, str]:
    """Load PANNs/AudioSet label to MixPrep role mappings."""
    mapping_path = Path(path) if path is not None else Path(__file__).with_name("audioclass_labels.json")
    try:
        raw = json.loads(mapping_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise AudioClassifierError(f"Could not read audio label mapping: {mapping_path}") from exc
    except json.JSONDecodeError as exc:
        raise AudioClassifierError(f"Invalid audio label mapping JSON: {mapping_path}") from exc
    if not isinstance(raw, Mapping):
        raise AudioClassifierError("Audio label mapping must be a JSON object.")
    return {str(label): _normalize_role(str(role)) for label, role in raw.items()}


def suggest_filename(path: str | Path, role: str) -> str:
    """Return a deterministic suggested filename for an identified role."""
    audio_path = Path(path)
    normalized_role = _normalize_role(role)
    if normalized_role not in MIXPREP_ROLES:
        normalized_role = "other"
    stem = _sanitize_filename_stem(audio_path.stem)
    if stem.casefold().startswith(f"{normalized_role}_"):
        return f"{stem}{audio_path.suffix}"
    return f"{normalized_role}_{stem}{audio_path.suffix}"


_NUMBA_CACHE_PATCHED = False


def _import_librosa_and_numpy() -> tuple[Any, Any]:
    _disable_numba_cache_for_frozen_app()
    try:
        import librosa
        import numpy as np
    except ImportError as exc:  # pragma: no cover - optional dependency in local dev.
        raise AudioClassifierError(
            "librosa and numpy are required for audio content classification. Install project dependencies first."
        ) from exc
    return librosa, np


def _disable_numba_cache_for_frozen_app() -> None:
    """Avoid numba source-locator failures when librosa is loaded from PyInstaller."""
    global _NUMBA_CACHE_PATCHED
    if _NUMBA_CACHE_PATCHED or not getattr(sys, "frozen", False):
        return
    try:
        import numba
    except ImportError:  # pragma: no cover - numba is a transitive librosa dependency.
        return

    def no_cache(decorator: Any) -> Any:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            kwargs["cache"] = False
            return decorator(*args, **kwargs)

        return wrapper

    numba.jit = no_cache(numba.jit)
    numba.njit = no_cache(numba.njit)
    numba.vectorize = no_cache(numba.vectorize)
    numba.guvectorize = no_cache(numba.guvectorize)
    _NUMBA_CACHE_PATCHED = True


class _PannsInferenceBackend:
    def __init__(
        self,
        checkpoint_path: str | Path | None = None,
        *,
        analysis_mode: str = "full",
        fast_window_seconds: float = DEFAULT_FAST_ANALYSIS_SECONDS,
        fast_scan_hop_seconds: float = DEFAULT_FAST_SCAN_HOP_SECONDS,
    ) -> None:
        self._audio_tagging: Any | None = None
        self._labels: Sequence[str] | None = None
        self._checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else None
        self._resolved_checkpoint_path: Path | None = None
        self.analysis_mode = _normalize_analysis_mode(analysis_mode)
        self.fast_window_seconds = float(fast_window_seconds)
        self.fast_scan_hop_seconds = float(fast_scan_hop_seconds)

    def predict(self, path: Path, *, top_k: int, sample_rate: int) -> Sequence[AudioPrediction]:
        audio = self._load_audio(path, self._effective_sample_rate(sample_rate))
        model = self._model()
        clipwise_output, _embedding = model.inference(audio[None, :])
        scores = clipwise_output[0]
        labels = self._label_names()
        ranked = sorted(enumerate(scores), key=lambda item: float(item[1]), reverse=True)[:top_k]
        return tuple(
            AudioPrediction(label=str(labels[index]), confidence=float(score))
            for index, score in ranked
            if index < len(labels)
        )

    def _load_audio(self, path: Path, sample_rate: int) -> Any:
        librosa, np = _import_librosa_and_numpy()
        offset, duration = _analysis_window_for_path(
            path,
            mode=self.analysis_mode,
            target_seconds=self.fast_window_seconds,
            hop_seconds=self.fast_scan_hop_seconds,
        )
        audio, _sr = librosa.load(path, sr=sample_rate, mono=True, offset=offset, duration=duration)
        minimum_samples = int(sample_rate * DEFAULT_MIN_AUDIO_SECONDS)
        if audio.size < minimum_samples:
            audio = np.pad(audio, (0, minimum_samples - audio.size))
        return audio

    def _model(self) -> Any:
        if self._audio_tagging is None:
            try:
                with _panns_inference_home():
                    from panns_inference import AudioTagging
            except ImportError as exc:
                raise AudioClassifierError(
                    "panns-inference is required for audio content classification. Install project dependencies first."
                ) from exc
            checkpoint_path = self._checkpoint()
            model = _panns_model_for_checkpoint(checkpoint_path, classes_num=len(self._label_names()))
            with _panns_torch_load_compat():
                self._audio_tagging = AudioTagging(
                    model=model,
                    checkpoint_path=str(checkpoint_path),
                    device="cpu",
                )
        return self._audio_tagging

    def _checkpoint(self) -> Path:
        if self._resolved_checkpoint_path is None:
            self._resolved_checkpoint_path = self._checkpoint_path or _discover_panns_checkpoint()
        return self._resolved_checkpoint_path

    def _effective_sample_rate(self, sample_rate: int) -> int:
        return 16000 if _is_16k_panns_checkpoint(self._checkpoint()) else sample_rate

    def _label_names(self) -> Sequence[str]:
        if self._labels is None:
            try:
                with _panns_inference_home():
                    from panns_inference import labels
            except ImportError as exc:
                raise AudioClassifierError(
                    "panns-inference labels are unavailable. Install project dependencies first."
                ) from exc
            self._labels = labels
        return self._labels


class _LibrosaFeatureAnalyzer:
    def __init__(
        self,
        *,
        analysis_mode: str = "full",
        fast_window_seconds: float = DEFAULT_FAST_ANALYSIS_SECONDS,
        fast_scan_hop_seconds: float = DEFAULT_FAST_SCAN_HOP_SECONDS,
    ) -> None:
        self.analysis_mode = _normalize_analysis_mode(analysis_mode)
        self.fast_window_seconds = float(fast_window_seconds)
        self.fast_scan_hop_seconds = float(fast_scan_hop_seconds)

    def analyze(self, path: Path, *, sample_rate: int) -> AudioFeatures | None:
        librosa, np = _import_librosa_and_numpy()

        try:
            offset, duration = _analysis_window_for_path(
                path,
                mode=self.analysis_mode,
                target_seconds=self.fast_window_seconds,
                hop_seconds=self.fast_scan_hop_seconds,
            )
            audio, sr = librosa.load(path, sr=sample_rate, mono=True, offset=offset, duration=duration)
        except (OSError, RuntimeError, ValueError):
            return None
        if audio.size == 0:
            return None

        duration = float(librosa.get_duration(y=audio, sr=sr)) or 0.0
        spectral_centroid = librosa.feature.spectral_centroid(y=audio, sr=sr)
        onset_envelope = librosa.onset.onset_strength(y=audio, sr=sr)
        onset_frames = librosa.onset.onset_detect(onset_envelope=onset_envelope, sr=sr)
        rms = librosa.feature.rms(y=audio)[0]
        zcr = librosa.feature.zero_crossing_rate(audio)[0]
        flatness = librosa.feature.spectral_flatness(y=audio)[0]
        stft = librosa.stft(audio)
        magnitudes = np.abs(stft)
        frequencies = librosa.fft_frequencies(sr=sr)
        low_bins = frequencies <= 250
        total_energy = float(np.sum(magnitudes))
        low_frequency_energy_ratio = float(np.sum(magnitudes[low_bins]) / (total_energy + 1e-9))
        harmonic, _percussive = librosa.effects.hpss(audio)
        harmonic_rms = librosa.feature.rms(y=harmonic)[0]

        peak_rms = float(np.max(rms)) if rms.size else 0.0
        sustain_threshold = peak_rms * 0.4
        rms_sustain_ratio = float(np.mean(rms >= sustain_threshold)) if peak_rms > 0 else 0.0
        rms_mean = float(np.mean(rms)) if rms.size else 0.0
        harmonic_rms_mean = float(np.mean(harmonic_rms)) if harmonic_rms.size else 0.0
        envelope_variation = float(np.std(rms) / (rms_mean + 1e-9)) if rms.size else 0.0

        return AudioFeatures(
            spectral_centroid_hz=float(np.mean(spectral_centroid)) if spectral_centroid.size else 0.0,
            onset_strength_mean=float(np.mean(onset_envelope)) if onset_envelope.size else 0.0,
            onset_density=float(len(onset_frames) / duration) if duration > 0 else 0.0,
            rms_energy_mean=rms_mean,
            rms_sustain_ratio=rms_sustain_ratio,
            zero_crossing_rate_mean=float(np.mean(zcr)) if zcr.size else 0.0,
            envelope_variation=envelope_variation,
            duration_seconds=duration,
            low_frequency_energy_ratio=low_frequency_energy_ratio,
            spectral_flatness_mean=float(np.mean(flatness)) if flatness.size else 0.0,
            harmonic_ratio=harmonic_rms_mean / (rms_mean + 1e-9) if rms_mean > 0 else 0.0,
        )


class MsClapBackend:
    """Optional CLAP fallback using the `msclap` package when installed."""

    def __init__(self, *, use_cuda: bool = False) -> None:
        self.use_cuda = use_cuda
        self._model: Any | None = None

    def query(self, path: Path, candidates: Mapping[str, Sequence[str]]) -> AudioPrediction | None:
        flattened = [(role, query) for role, queries in candidates.items() for query in queries]
        if not flattened:
            return None
        model = self._load_model()
        query_texts = [query for _role, query in flattened]
        try:
            audio_embeddings = model.get_audio_embeddings([str(path)])
            text_embeddings = model.get_text_embeddings(query_texts)
        except AttributeError as exc:
            raise AudioClassifierError("Installed CLAP backend does not expose msclap embedding APIs.") from exc
        scores = _cosine_scores(audio_embeddings[0], text_embeddings)
        best_index, best_score = max(enumerate(scores), key=lambda item: item[1])
        role, _query = flattened[best_index]
        return AudioPrediction(label=role, confidence=float(best_score)) if role in MIXPREP_ROLES else None

    def _load_model(self) -> Any:
        if self._model is None:
            try:
                from msclap import CLAP
            except ImportError as exc:
                raise AudioClassifierError("CLAP fallback requires the optional `msclap` package.") from exc
            self._model = CLAP(version="2023", use_cuda=self.use_cuda)
        return self._model


def _cosine_scores(audio_embedding: Any, text_embeddings: Any) -> list[float]:
    try:
        import numpy as np
    except ImportError as exc:
        raise AudioClassifierError("CLAP fallback requires numpy for cosine scoring.") from exc
    audio = np.asarray(audio_embedding, dtype=float)
    texts = np.asarray(text_embeddings, dtype=float)
    audio_norm = np.linalg.norm(audio) or 1.0
    text_norms = np.linalg.norm(texts, axis=1)
    text_norms[text_norms == 0] = 1.0
    return list((texts @ audio) / (text_norms * audio_norm))


def _refine_synth_role(features: AudioFeatures) -> str:
    if features.spectral_centroid_hz < 250 and features.rms_energy_mean > 0.005:
        return "synth_bass"
    if features.zero_crossing_rate_mean > 0.14 and features.envelope_variation > 0.9:
        return "synth_fx"
    if features.onset_density < 0.8 and features.rms_sustain_ratio > 0.65:
        return "synth_pad"
    if features.onset_density >= 1.2 and 250 <= features.spectral_centroid_hz <= 4500:
        return "synth_keys"
    return "synth_keys"


def _refine_bass_role(features: AudioFeatures, labels: set[str], fallback_role: str) -> str:
    low_frequency_dominant = (
        features.low_frequency_energy_ratio >= 0.45
        and features.spectral_centroid_hz <= 850
    ) or features.spectral_centroid_hz < 250
    if not low_frequency_dominant:
        return fallback_role
    synth_like = (
        "synthesizer" in labels
        or features.spectral_flatness_mean >= 0.18
        or (features.zero_crossing_rate_mean >= 0.08 and features.harmonic_ratio <= 0.55)
    )
    return "synth_bass" if synth_like else "bass"


def _refine_vocal_role(features: AudioFeatures) -> str:
    solo_like = (
        features.harmonic_ratio >= 0.6
        and features.spectral_flatness_mean <= 0.16
        and features.onset_density <= 2.5
    )
    return "lead_vocal" if solo_like else "backing_vocal"


def _refine_guitar_role(features: AudioFeatures) -> str:
    if features.onset_density >= 1.4:
        return "rhythm_guitar"
    if features.onset_density <= 0.9:
        return "lead_guitar"
    return "guitar"


def _confidence_for_role(
    predictions: Sequence[AudioPrediction],
    role: str,
    label_mapping: Mapping[str, str],
) -> float:
    for prediction in predictions:
        normalized_label = _normalize_label(prediction.label)
        if normalized_label == role or label_mapping.get(normalized_label) == role:
            return float(prediction.confidence)
    return 0.0


def _is_moderate_confidence(confidence: float) -> bool:
    return 0.3 <= confidence <= 0.7


def _normalize_label_mapping(mapping: Mapping[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for label, role in mapping.items():
        normalized_role = _normalize_role(role)
        normalized[_normalize_label(label)] = normalized_role if normalized_role in MIXPREP_ROLES else "other"
    return normalized


def _normalize_label(label: str) -> str:
    return re.sub(r"\s+", " ", str(label).casefold().replace("_", " ")).strip()


def _normalize_role(role: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(role).casefold()).strip("_")


def _normalize_analysis_mode(value: str) -> str:
    normalized = str(value).strip().lower()
    if normalized not in {"full", "fast"}:
        raise AudioClassifierError("analysis_mode must be 'full' or 'fast'.")
    return normalized


def _analysis_window_for_path(
    path: Path,
    *,
    mode: str,
    target_seconds: float,
    hop_seconds: float,
) -> tuple[float, float | None]:
    if _normalize_analysis_mode(mode) == "full":
        return 0.0, None
    return find_loudest_analysis_window(path, target_seconds=target_seconds, hop_seconds=hop_seconds)


def find_loudest_analysis_window(
    path: str | Path,
    *,
    target_seconds: float = DEFAULT_FAST_ANALYSIS_SECONDS,
    hop_seconds: float = DEFAULT_FAST_SCAN_HOP_SECONDS,
) -> tuple[float, float | None]:
    """Return the loudest RMS window for fast content recognition.

    The window is positioned by loudness rather than fixed time, which helps
    spot mics expose their intended instrument even in live classical spill.
    """
    audio_path = Path(path)
    try:
        import numpy as np
        import soundfile as sf
    except ImportError as exc:
        raise AudioClassifierError("soundfile and numpy are required for fast audio analysis.") from exc

    try:
        info = sf.info(str(audio_path))
    except (OSError, RuntimeError, ValueError):
        return 0.0, target_seconds

    samplerate = int(info.samplerate or 0)
    total_frames = int(info.frames or 0)
    if samplerate <= 0 or total_frames <= 0:
        return 0.0, target_seconds

    target_frames = max(1, int(float(target_seconds) * samplerate))
    if total_frames <= target_frames:
        return 0.0, None

    hop_frames = max(1, int(float(hop_seconds) * samplerate))
    overlap = max(0, target_frames - hop_frames)
    best_start = 0
    best_rms = -1.0
    start = 0
    try:
        for block in sf.blocks(str(audio_path), blocksize=target_frames, overlap=overlap, always_2d=True):
            if len(block) == 0:
                continue
            samples = np.asarray(block, dtype=float)
            rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
            if rms > best_rms:
                best_rms = rms
                best_start = start
            start += hop_frames
    except (OSError, RuntimeError, ValueError):
        return 0.0, target_seconds

    max_start = max(0, total_frames - target_frames)
    best_start = min(best_start, max_start)
    return best_start / samplerate, float(target_seconds)


def _sanitize_filename_stem(stem: str) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", stem.strip())
    sanitized = re.sub(r"_+", "_", sanitized).strip("._-")
    return sanitized or "audio"


def _discover_panns_checkpoint() -> Path:
    env_path = os.environ.get(PANNS_CHECKPOINT_ENV)
    if env_path:
        checkpoint_path = Path(env_path).expanduser()
        if checkpoint_path.is_file():
            return checkpoint_path
        raise AudioClassifierError(f"{PANNS_CHECKPOINT_ENV} does not point to a file: {checkpoint_path}")

    for panns_data in _bundled_panns_checkpoint_dirs():
        default_path = panns_data / "Cnn14_mAP=0.431.pth"
        if default_path.is_file() and default_path.stat().st_size >= MIN_PANNS_CHECKPOINT_BYTES:
            return default_path
        candidates = sorted(
            path
            for path in panns_data.glob("Cnn14*.pth")
            if path.is_file() and path.stat().st_size >= MIN_PANNS_CHECKPOINT_BYTES
        )
        if candidates:
            return candidates[0]

    panns_data = Path.home() / "panns_data"
    default_path = panns_data / "Cnn14_mAP=0.431.pth"
    if default_path.is_file() and default_path.stat().st_size >= MIN_PANNS_CHECKPOINT_BYTES:
        return default_path

    candidates = sorted(
        path
        for path in panns_data.glob("Cnn14*.pth")
        if path.is_file() and path.stat().st_size >= MIN_PANNS_CHECKPOINT_BYTES
    )
    if candidates:
        return candidates[0]

    raise AudioClassifierError(
        "PANNs checkpoint not found. Download Cnn14_mAP=0.431.pth to ~/panns_data, "
        f"bundle it in MixPrepRuntime/models/panns, or set {PANNS_CHECKPOINT_ENV}."
    )


def _bundled_panns_checkpoint_dirs() -> list[Path]:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve()
        candidates.extend(parent / "models" / "panns" for parent in executable.parents)
    candidates.append(Path.cwd() / "models" / "panns")
    unique: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate not in seen:
            unique.append(candidate)
            seen.add(candidate)
    return unique


@contextmanager
def _panns_inference_home() -> Any:
    bundled_home = _bundled_panns_home()
    if bundled_home is None:
        yield
        return

    old_home = os.environ.get("HOME")
    os.environ["HOME"] = str(bundled_home)
    try:
        yield
    finally:
        if old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = old_home


def _bundled_panns_home() -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve()
        candidates.extend(parent for parent in executable.parents)
    candidates.append(Path.cwd())
    for candidate in candidates:
        labels_path = candidate / "panns_data" / "class_labels_indices.csv"
        if labels_path.is_file():
            return candidate
    return None


def _panns_model_for_checkpoint(checkpoint_path: Path, *, classes_num: int) -> Any | None:
    if not _is_16k_panns_checkpoint(checkpoint_path):
        return None
    try:
        from panns_inference.models import Cnn14
    except ImportError as exc:
        raise AudioClassifierError("panns-inference model classes are unavailable.") from exc
    return Cnn14(
        sample_rate=16000,
        window_size=512,
        hop_size=160,
        mel_bins=64,
        fmin=50,
        fmax=8000,
        classes_num=classes_num,
    )


def _is_16k_panns_checkpoint(checkpoint_path: Path) -> bool:
    return "16k" in checkpoint_path.name.casefold()


@contextmanager
def _panns_torch_load_compat() -> Any:
    try:
        import torch
    except ImportError as exc:
        raise AudioClassifierError("panns-inference requires torch for checkpoint loading.") from exc

    original_load = torch.load

    def compatible_load(*args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("weights_only", False)
        return original_load(*args, **kwargs)

    torch.load = compatible_load
    try:
        yield
    finally:
        torch.load = original_load
