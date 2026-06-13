from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence
import wave

from mixprep.audio_classify import (
    AudioContentClassifier,
    AudioFeatures,
    AudioPrediction,
    DEFAULT_CLAP_QUERIES,
    find_loudest_analysis_window,
    load_label_mapping,
    suggest_filename,
)


class FakePannsBackend:
    def __init__(self, predictions: Sequence[AudioPrediction]) -> None:
        self.predictions = predictions

    def predict(self, path: Path, *, top_k: int, sample_rate: int) -> Sequence[AudioPrediction]:
        return self.predictions[:top_k]


class FakeClapBackend:
    def __init__(self, prediction: AudioPrediction | None) -> None:
        self.prediction = prediction

    def query(
        self,
        path: Path,
        candidates: Mapping[str, Sequence[str]],
    ) -> AudioPrediction | None:
        return self.prediction


class FakeFeatureAnalyzer:
    def __init__(self, features: AudioFeatures | None) -> None:
        self.features = features

    def analyze(self, path: Path, *, sample_rate: int) -> AudioFeatures | None:
        return self.features


def test_classifies_top_panns_label_to_mixprep_role() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend(
            [
                AudioPrediction("Speech", 0.92),
                AudioPrediction("Music", 0.6),
            ]
        )
    )

    result = classifier.classify_file("Lead Vox.wav")

    assert result.detected_instrument == "vocals"
    assert result.confidence == 0.92
    assert result.suggested_filename == "vocals_Lead_Vox.wav"
    assert result.source == "panns"
    assert [prediction.label for prediction in result.top_predictions] == ["Speech", "Music"]


def test_uses_first_mapped_prediction_when_top_label_is_not_mixprep_specific() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend(
            [
                AudioPrediction("Music", 0.88),
                AudioPrediction("Electric guitar", 0.71),
            ]
        )
    )

    result = classifier.classify_file("take 01.aiff")

    assert result.detected_instrument == "electric_guitar"
    assert result.confidence == 0.71


def test_falls_back_to_clap_when_panns_confidence_is_low() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Music", 0.2)]),
        clap_backend=FakeClapBackend(AudioPrediction("cello", 0.64)),
        label_mapping={"cello": "strings", "Music": "other"},
        confidence_threshold=0.35,
    )

    result = classifier.classify_file("ambiguous.flac")

    assert result.detected_instrument == "strings"
    assert result.confidence == 0.64
    assert result.source == "clap"


def test_clap_backend_can_return_mixprep_role_directly() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Music", 0.2)]),
        clap_backend=FakeClapBackend(AudioPrediction("vocals", 0.7)),
        confidence_threshold=0.35,
    )

    result = classifier.classify_file("ambiguous.wav")

    assert result.detected_instrument == "vocals"
    assert result.source == "clap"


def test_keeps_panns_result_when_clap_is_weaker() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Piano", 0.3)]),
        clap_backend=FakeClapBackend(AudioPrediction("violin", 0.2)),
        confidence_threshold=0.35,
    )

    result = classifier.classify_file("keys.wav")

    assert result.detected_instrument == "piano"
    assert result.confidence == 0.3
    assert result.source == "panns"


def test_loads_default_mapping_and_suggests_stable_filename() -> None:
    mapping = load_label_mapping()

    assert mapping["Bass guitar"] == "bass"
    assert mapping["Strum"] == "rhythm_guitar"
    assert mapping["Electric guitar"] == "electric_guitar"
    assert mapping["Violin, fiddle"] == "strings"
    assert mapping["Dizi"] == "chinese_folk"
    assert mapping["Shakuhachi"] == "world_folk"
    assert mapping["Brass instrument"] == "brass"
    assert mapping["Piano"] == "piano"
    assert suggest_filename("drums_Kick In.wav", "drums") == "drums_Kick_In.wav"
    assert suggest_filename("Room Mic.wav", "not-a-role") == "other_Room_Mic.wav"


def test_strum_prediction_refines_guitar_to_rhythm_guitar() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend(
            [
                AudioPrediction("Guitar", 0.86),
                AudioPrediction("Strum", 0.7),
            ]
        )
    )

    result = classifier.classify_file("guitar.wav")

    assert result.detected_instrument == "rhythm_guitar"


def test_synthesizer_features_refine_to_synth_pad() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Synthesizer", 0.82)]),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=900,
                onset_strength_mean=0.1,
                onset_density=0.2,
                rms_energy_mean=0.04,
                rms_sustain_ratio=0.9,
                zero_crossing_rate_mean=0.03,
                envelope_variation=0.2,
                duration_seconds=8.0,
            )
        ),
    )

    result = classifier.classify_file("pad.wav")

    assert result.detected_instrument == "synth_pad"


def test_guitar_features_refine_sparse_part_to_lead_guitar() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Guitar", 0.77)]),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=1800,
                onset_strength_mean=0.2,
                onset_density=0.5,
                rms_energy_mean=0.02,
                rms_sustain_ratio=0.35,
                zero_crossing_rate_mean=0.05,
                envelope_variation=0.5,
                duration_seconds=6.0,
            )
        ),
    )

    result = classifier.classify_file("lead.wav")

    assert result.detected_instrument == "lead_guitar"


def test_moderate_strings_prediction_refines_low_frequency_part_to_bass() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Strings", 0.55)]),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=420,
                onset_strength_mean=0.15,
                onset_density=0.7,
                rms_energy_mean=0.04,
                rms_sustain_ratio=0.75,
                zero_crossing_rate_mean=0.03,
                envelope_variation=0.35,
                duration_seconds=7.0,
                low_frequency_energy_ratio=0.68,
                spectral_flatness_mean=0.08,
                harmonic_ratio=0.72,
            )
        ),
    )

    result = classifier.classify_file("upright.wav")

    assert result.detected_instrument == "bass"


def test_moderate_bass_prediction_refines_synth_like_low_end_to_synth_bass() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend(
            [
                AudioPrediction("Bass guitar", 0.52),
                AudioPrediction("Synthesizer", 0.41),
            ]
        ),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=210,
                onset_strength_mean=0.2,
                onset_density=1.0,
                rms_energy_mean=0.05,
                rms_sustain_ratio=0.8,
                zero_crossing_rate_mean=0.1,
                envelope_variation=0.25,
                duration_seconds=5.0,
                low_frequency_energy_ratio=0.74,
                spectral_flatness_mean=0.22,
                harmonic_ratio=0.45,
            )
        ),
    )

    result = classifier.classify_file("sub.wav")

    assert result.detected_instrument == "synth_bass"


def test_high_confidence_strings_prediction_does_not_trigger_bass_refinement() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Strings", 0.91)]),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=300,
                onset_strength_mean=0.1,
                onset_density=0.5,
                rms_energy_mean=0.04,
                rms_sustain_ratio=0.8,
                zero_crossing_rate_mean=0.02,
                envelope_variation=0.2,
                duration_seconds=8.0,
                low_frequency_energy_ratio=0.8,
            )
        ),
    )

    result = classifier.classify_file("section.wav")

    assert result.detected_instrument == "strings"


def test_moderate_vocal_prediction_refines_to_lead_vocal() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Speech", 0.58)]),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=1600,
                onset_strength_mean=0.2,
                onset_density=1.2,
                rms_energy_mean=0.03,
                rms_sustain_ratio=0.5,
                zero_crossing_rate_mean=0.06,
                envelope_variation=0.45,
                duration_seconds=6.0,
                low_frequency_energy_ratio=0.12,
                spectral_flatness_mean=0.09,
                harmonic_ratio=0.76,
            )
        ),
    )

    result = classifier.classify_file("lead_vox.wav")

    assert result.detected_instrument == "lead_vocal"


def test_moderate_vocal_prediction_refines_to_backing_vocal() -> None:
    classifier = AudioContentClassifier(
        panns_backend=FakePannsBackend([AudioPrediction("Singing", 0.6)]),
        feature_analyzer=FakeFeatureAnalyzer(
            AudioFeatures(
                spectral_centroid_hz=2400,
                onset_strength_mean=0.25,
                onset_density=3.1,
                rms_energy_mean=0.025,
                rms_sustain_ratio=0.65,
                zero_crossing_rate_mean=0.09,
                envelope_variation=0.35,
                duration_seconds=6.0,
                low_frequency_energy_ratio=0.08,
                spectral_flatness_mean=0.24,
                harmonic_ratio=0.42,
            )
        ),
    )

    result = classifier.classify_file("bvs.wav")

    assert result.detected_instrument == "backing_vocal"


def test_clap_queries_include_vocal_and_folk_subroles() -> None:
    assert "lead_vocal" in DEFAULT_CLAP_QUERIES
    assert "backing_vocal" in DEFAULT_CLAP_QUERIES
    assert DEFAULT_CLAP_QUERIES["rise_hit"] == (
        "riser transition",
        "impact hit",
        "cinematic rise and hit",
        "uplifter downlifter",
        "whoosh impact",
    )
    assert DEFAULT_CLAP_QUERIES["chinese_folk"] == (
        "dizi",
        "erhu",
        "pipa",
        "guzheng",
        "yangqin",
        "suona",
        "sheng",
        "xiao",
        "zhongruan",
    )
    assert DEFAULT_CLAP_QUERIES["world_folk"] == (
        "sitar",
        "tambura",
        "didgeridoo",
        "kalimba",
        "shakuhachi",
        "koto",
    )


def test_fast_analysis_window_uses_loudest_audio_region(tmp_path: Path) -> None:
    path = tmp_path / "loud_middle.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(3)
        wav.setframerate(48_000)
        samples = ([10_000] * 48_000) + ([1_200_000] * 48_000) + ([10_000] * 48_000)
        wav.writeframes(b"".join(int(sample).to_bytes(3, byteorder="little", signed=True) for sample in samples))

    offset, duration = find_loudest_analysis_window(path, target_seconds=1.0, hop_seconds=1.0)

    assert offset == 1.0
    assert duration == 1.0
