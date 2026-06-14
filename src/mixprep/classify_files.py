"""Audio file discovery and deterministic filename classification."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
import shutil
from typing import TYPE_CHECKING, Any
import re
import struct
import wave

if TYPE_CHECKING:
    from mixprep.audio_classify import AudioContentClassifier, AudioContentResult
    from mixprep.presets import TrackTemplate
else:
    AudioContentClassifier = Any
    AudioContentResult = Any
    TrackTemplate = Any

from mixprep.audio_classify import AudioClassifierError


AUDIO_EXTENSIONS = frozenset({".wav", ".aif", ".aiff", ".mp3"})
UNKNOWN_ROLE = "unknown"
UNKNOWN_TARGET_TRACK = "Other"
DEFAULT_CONTENT_CONFIDENCE_THRESHOLD = 0.35
HIGH_CONTENT_CONFIDENCE_THRESHOLD = 0.6
CONTENT_CLASSIFIER_SOURCES = frozenset({"panns", "clap"})
STRUCTURAL_FILENAME_ROLES = frozenset({"main_pair", "solo", "harpsichord"})
BROAD_CONTENT_ROLES = frozenset({"strings", "woodwinds", "brass", "percussion", "guitar", "vocals", "keys", "other"})
SOLO_DETAIL_LABEL_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("violin", ("violin", "fiddle")),
    ("viola", ("viola",)),
    ("cello", ("cello",)),
    ("double_bass", ("double bass", "contrabass", "upright bass")),
    ("piano", ("piano",)),
    ("harpsichord", ("harpsichord", "cembalo", "clavecin")),
    ("flute", ("flute",)),
    ("clarinet", ("clarinet",)),
    ("oboe", ("oboe",)),
    ("bassoon", ("bassoon",)),
    ("trumpet", ("trumpet",)),
    ("trombone", ("trombone",)),
    ("horn", ("french horn", "horn")),
)
DRUM_ROLES = frozenset({"drums", "drum", "percussion"})
ORCHESTRAL_ROLES = frozenset({"strings", "woodwinds", "brass", "percussion", "orchestra"})
PIANO_ROLES = frozenset({"piano", "harpsichord", "keys", "synth_keys"})
SYNTH_ROLES = frozenset({"synth_pad", "synth_keys", "synth_bass", "synth_fx", "rise_hit", "keys"})
VOCAL_ROLES = frozenset({"vocals", "lead_vocal", "backing_vocal", "vocal"})
PLAYING_TECHNIQUE_TOKENS = frozenset(
    {
        "sus",
        "sustain",
        "sustains",
        "sustained",
        "long",
        "short",
        "leg",
        "legato",
        "stac",
        "stacc",
        "staccato",
        "spic",
        "spicc",
        "spiccato",
        "pizz",
        "pizzicato",
        "arco",
        "trem",
        "tremolo",
        "trill",
        "trills",
        "marc",
        "marcato",
        "ten",
        "tenuto",
        "mute",
        "muted",
        "sord",
        "sordino",
        "con",
        "senza",
        "pont",
        "ponticello",
        "sul",
        "harm",
        "harmonic",
        "harmonics",
        "gliss",
        "glissando",
        "run",
        "runs",
        "fall",
        "falls",
        "rip",
        "rips",
        "shake",
        "shakes",
        "flutter",
        "fluttertongue",
        "flutter_tongue",
        "roll",
        "rolls",
        "hit",
        "hits",
        "accent",
        "accents",
    }
)
POP_INSTRUMENT_ROLES = frozenset(
    {
        "bass",
        "guitar",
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
        "instrument",
        "instrument_stem",
        "instruments",
    }
)

FILENAME_ROLE_ALIASES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "lead_vocal",
        ("lv", "leadvox", "leadvoxmain", "leadvocal", "mainvox", "mainvocal", "voxlead"),
        ("lead vocal", "lead vox", "main vocal", "main vox", "solo vocal"),
    ),
    (
        "backing_vocal",
        (
            "bv",
            "bvs",
            "bgv",
            "bgvs",
            "bvox",
            "backvox",
            "backingvox",
            "backingvocal",
            "backingvocals",
            "harmony",
            "harmonies",
            "choir",
        ),
        ("backing vocal", "backing vocals", "backing vox", "background vocal", "background vocals", "background vox", "vocal harmony"),
    ),
    ("vocals", ("voc", "vox", "vocal", "vocals", "voice", "singer", "singing"), ()),
    (
        "drums",
        (
            "bd",
            "kick",
            "kck",
            "kk",
            "sn",
            "snare",
            "rim",
            "clap",
            "hat",
            "hihat",
            "hh",
            "oh",
            "overhead",
            "overheads",
            "ride",
            "crash",
            "cym",
            "cymbal",
            "cymbals",
            "tom",
            "toms",
            "floor",
            "room",
            "drum",
            "drums",
        ),
        ("bass drum", "drum kit", "drum room"),
    ),
    (
        "percussion",
        (
            "perc",
            "percussion",
            "timp",
            "timpani",
            "gran",
            "cassa",
            "bassdrum",
            "tamb",
            "tambourine",
            "shaker",
            "conga",
            "bongo",
            "djembe",
            "taiko",
            "gong",
            "triangle",
            "marimba",
            "xylophone",
            "glock",
            "vibes",
            "vibraphone",
            "tam",
            "loop",
        ),
        ("gran cassa", "bass drum", "percussion loop"),
    ),
    ("synth_bass", ("sub", "subbass", "synthbass", "808"), ("synth bass", "sub bass")),
    ("bass", ("bass", "ebass", "upright", "contrabass"), ("e bass", "electric bass", "double bass", "upright bass")),
    ("acoustic_guitar", ("ag", "agt", "agta", "acgtr", "nylon", "steel"), ("acoustic guitar", "a guitar")),
    ("electric_guitar", ("eg", "egt", "egta", "elgtr", "distgtr"), ("electric guitar", "e guitar")),
    ("rhythm_guitar", ("rhythmgtr", "rythgta", "strum", "strumming"), ("rhythm guitar", "guitar strum")),
    ("lead_guitar", ("leadgtr", "gtrsolo"), ("lead guitar", "guitar solo")),
    ("guitar", ("gtr", "guitar", "guitars"), ()),
    ("piano", ("piano", "pno", "pf"), ("grand piano", "upright piano")),
    ("harpsichord", ("harpsichord", "cembalo", "clavecin"), ()),
    ("keys", ("keys", "key", "rhodes", "wurlitzer", "wurli", "organ", "hammond", "ep"), ("electric piano",)),
    (
        "main_pair",
        (
            "ab",
            "ortf",
            "decca",
            "stlr",
            "xy",
            "ms",
            "mid",
            "side",
            "midside",
            "blumlein",
            "nos",
            "din",
            "main",
            "mainpair",
            "tree",
            "foa",
            "ambi",
            "ambisonic",
            "ambisonics",
            "hoa",
        ),
        (
            "main pair",
            "stereo pair",
            "stereo lr",
            "decca tree",
            "m s",
            "mid side",
            "main mic",
            "main microphone",
            "surround mic",
            "surround microphone",
            "room array",
            "immersive mic",
            "immersive microphone",
            "ambisonic mic",
            "ambisonics mic",
        ),
    ),
    ("solo", ("solo",), ()),
    ("synth_pad", ("pad", "pads", "drone", "texture", "textures", "atmo", "atmosphere", "ambience", "ambient"), ()),
    (
        "rise_hit",
        (
            "rise",
            "riser",
            "risers",
            "hit",
            "hits",
            "impact",
            "impacts",
            "boom",
            "braam",
            "whoosh",
            "woosh",
            "sweep",
            "swish",
            "downlifter",
            "uplifter",
            "transition",
            "trans",
        ),
        ("rise hit", "rise and hit", "riser hit", "impact hit", "trailer hit"),
    ),
    ("synth_fx", ("fx", "sfx", "effect", "effects", "noise", "zap", "glitch", "reverse", "stutter"), ()),
    ("synth_keys", ("synth", "syn", "arp", "arpeggio", "pluck", "plucks", "lead"), ("synth lead", "synth keys")),
    (
        "strings",
        (
            "str",
            "strings",
            "string",
            "vln",
            "vi",
            "vi1",
            "vi2",
            "violin",
            "vla",
            "va",
            "viola",
            "vc",
            "cello",
            "cb",
            "db",
            "doublebass",
            "contrabass",
        ),
        ("double bass", "string section"),
    ),
    (
        "woodwinds",
        (
            "ww",
            "woodwind",
            "woodwinds",
            "fl",
            "flute",
            "picc",
            "piccolo",
            "ob",
            "oboe",
            "cl",
            "clarinet",
            "bcl",
            "bassclarinet",
            "bassoon",
            "fg",
            "bn",
            "sax",
            "saxophone",
        ),
        ("bass clarinet",),
    ),
    (
        "brass",
        ("brass", "bs", "tp", "tpt", "trumpet", "tb", "tbn", "trombone", "horn", "cor", "fh", "frenchhorn", "tuba", "euph", "euphonium"),
        ("french horn", "brass section"),
    ),
    (
        "chinese_folk",
        (
            "dizi",
            "xiao",
            "shakuhachi",
            "erhu",
            "pipa",
            "guzheng",
            "yangqin",
            "suona",
            "sheng",
            "zhongruan",
            "ruan",
            "guqin",
            "hulusi",
            "bawu",
        ),
        ("bamboo flute",),
    ),
    (
        "world_folk",
        (
            "sitar",
            "koto",
            "duduk",
            "oud",
            "bouzouki",
            "mandolin",
            "banjo",
            "kalimba",
            "didgeridoo",
            "tabla",
            "sarangi",
            "tambura",
        ),
        (),
    ),
)

UNICODE_FILENAME_ROLE_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("chinese_folk", ("笛子", "竹笛", "箫", "萧", "尺八", "二胡", "琵琶", "古筝", "扬琴", "唢呐", "笙", "中阮", "阮", "古琴", "葫芦丝", "巴乌")),
)


@dataclass(frozen=True)
class ClassifiedAudioFile:
    """A source audio file classified for import planning."""

    path: Path
    channel_count: int | None
    duration_seconds: float | None
    detected_role: str
    target_track: str
    confidence: str
    classifier_source: str = "filename"
    detected_detail: str | None = None

    @property
    def channel_format(self) -> str:
        """Return the common mono/stereo label for the detected channel count."""
        if self.channel_count == 1:
            return "mono"
        if self.channel_count == 2:
            return "stereo"
        if self.channel_count is None:
            return "unknown"
        return f"{self.channel_count}ch"


# Backward-friendly alias for the task wording.
ClassifyAudioFile = ClassifiedAudioFile


def classify_audio_files(
    directory: str | Path,
    classification_rules: Sequence[Mapping[str, Any]] = (),
    *,
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]] | None = None,
    recursive: bool = True,
    manual_overrides: Mapping[str, str] | None = None,
    audio_content_classifier: AudioContentClassifier | None = None,
    role_target_mapping: Mapping[str, str] | None = None,
) -> list[ClassifiedAudioFile]:
    """Scan a directory and classify supported audio files.

    `classification_rules` accepts the validated preset shape:
    `{"role": "drums", "match": {"names": [...], "prefixes": [...]}}`.
    `manual_overrides` maps file names, stems, or full paths to role names.
    """
    root = Path(directory).expanduser()
    if not root.exists():
        raise FileNotFoundError(f"Audio directory not found: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Audio path is not a directory: {root}")

    files = sorted(
        path
        for path in (root.rglob("*") if recursive else root.iterdir())
        if is_supported_audio_path(path)
    )
    return [
        classify_audio_file(
            path,
            classification_rules,
            track_templates=track_templates,
            manual_overrides=manual_overrides,
            audio_content_classifier=audio_content_classifier,
            role_target_mapping=role_target_mapping,
        )
        for path in files
    ]


def is_supported_audio_path(path: str | Path) -> bool:
    """Return whether a path is a real supported audio file candidate."""
    audio_path = Path(path)
    return audio_path.is_file() and audio_path.suffix.lower() in AUDIO_EXTENSIONS and not audio_path.name.startswith("._")


def classify_audio_file(
    path: str | Path,
    classification_rules: Sequence[Mapping[str, Any]] = (),
    *,
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]] | None = None,
    manual_overrides: Mapping[str, str] | None = None,
    audio_content_classifier: AudioContentClassifier | None = None,
    role_target_mapping: Mapping[str, str] | None = None,
) -> ClassifiedAudioFile:
    """Classify one audio file by metadata and filename rules."""
    audio_path = Path(path)
    metadata = read_audio_metadata(audio_path)
    content_result = _classify_audio_content(audio_path, audio_content_classifier)
    if content_result is not None and _content_confidence_is_usable(content_result, audio_content_classifier):
        raw_content_result = content_result
        content_result = cross_validate_content_with_filename(audio_path, content_result)
        role = _normalize_role(content_result.detected_instrument)
        target_role = resolve_preset_target_role(
            role,
            track_templates=track_templates,
            role_target_mapping=role_target_mapping,
        )
        return ClassifiedAudioFile(
            path=audio_path,
            channel_count=metadata.channel_count,
            duration_seconds=metadata.duration_seconds,
            detected_role=role,
            target_track=resolve_target_track(target_role, track_templates),
            confidence=_format_content_confidence(content_result.confidence),
            classifier_source=str(content_result.source).strip().lower() or "cross_validated",
            detected_detail=_detected_detail_for_role(audio_path, role, raw_content_result),
        )

    role, confidence = _detect_role(audio_path, classification_rules, manual_overrides or {})
    target_track = resolve_target_track(role, track_templates)
    return ClassifiedAudioFile(
        path=audio_path,
        channel_count=metadata.channel_count,
        duration_seconds=metadata.duration_seconds,
        detected_role=role,
        target_track=target_track,
        confidence=confidence,
        classifier_source="filename",
        detected_detail=_detected_detail_for_role(audio_path, role, None),
    )


def cross_validate_content_with_filename(path: str | Path, content_result: AudioContentResult) -> AudioContentResult:
    """Resolve content-vs-filename conflicts using confidence bands.

    High-confidence content wins for ordinary instrument/vocal labels. Filename
    clues win for structural recording labels such as AB/main-pair or solo mics,
    because the model hears musical content rather than the intended routing
    category. Medium-confidence content wins unless the filename has a clear,
    incompatible role clue. Low-confidence content uses filename clues when
    available.
    """
    audio_path = Path(path)
    content_role = _normalize_role(str(content_result.detected_instrument))
    filename_role = _filename_role_clue(audio_path)
    confidence = _safe_float(getattr(content_result, "confidence", None), default=0.0)

    if filename_role in STRUCTURAL_FILENAME_ROLES:
        return _copy_content_result(content_result, detected_instrument=filename_role, source="cross_validated")

    if filename_role in {"lead_vocal", "backing_vocal"} and content_role in {"lead_vocal", "backing_vocal"}:
        return _copy_content_result(content_result, detected_instrument=filename_role, source="cross_validated")

    if filename_role is not None and content_role in BROAD_CONTENT_ROLES and _roles_contradict(content_role, filename_role):
        return _copy_content_result(content_result, detected_instrument=filename_role, source="cross_validated")

    if filename_role is None or confidence >= HIGH_CONTENT_CONFIDENCE_THRESHOLD:
        return _copy_content_result(content_result, detected_instrument=content_role, source="cross_validated")

    if confidence < DEFAULT_CONTENT_CONFIDENCE_THRESHOLD:
        return _copy_content_result(content_result, detected_instrument=filename_role, source="cross_validated")

    if _roles_contradict(content_role, filename_role):
        return _copy_content_result(content_result, detected_instrument=filename_role, source="cross_validated")

    return _copy_content_result(content_result, detected_instrument=content_role, source="cross_validated")


def rename_classified_files(classified_files: Sequence[ClassifiedAudioFile]) -> dict[Path, Path]:
    """Rename files to `{detected_role}_{clean_original_stem}{extension}`.

    Duplicate destination names in the same folder get `_2`, `_3`, etc.
    """
    renamed: dict[Path, Path] = {}
    reserved: set[Path] = set()
    for audio_file in classified_files:
        old_path = Path(audio_file.path)
        role = _rename_role_prefix(audio_file)
        stem = _clean_filename_part(old_path.stem) or "audio"
        destination = _unique_destination(old_path.with_name(f"{role}_{stem}{old_path.suffix}"), reserved)
        reserved.add(destination)
        if old_path == destination:
            renamed[old_path] = old_path
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        old_path.rename(destination)
        renamed[old_path] = destination
    return renamed


def _rename_role_prefix(audio_file: ClassifiedAudioFile) -> str:
    role = _clean_filename_part(audio_file.detected_role) or UNKNOWN_ROLE
    detail = _clean_filename_part(audio_file.detected_detail or "")
    if role == "solo" and detail:
        return f"{role}_{detail}"
    return role


def organize_classified_files(
    classified_files: Sequence[ClassifiedAudioFile],
    *,
    path_mapping: Mapping[str | Path, str | Path] | None = None,
    root: str | Path | None = None,
) -> dict[str, list[Path]]:
    """Move classified files into Drums, Vocals, Instruments, and Other folders."""
    normalized_mapping = {Path(old): Path(new) for old, new in (path_mapping or {}).items()}
    folder_structure: dict[str, list[Path]] = {"Drums": [], "Vocals": [], "Instruments": [], "Other": []}
    reserved: set[Path] = set()

    for audio_file in classified_files:
        current_path = normalized_mapping.get(Path(audio_file.path), Path(audio_file.path))
        folder = _folder_for_role(audio_file.detected_role)
        base_root = Path(root) if root is not None else current_path.parent
        destination_dir = base_root / folder
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = _unique_destination(destination_dir / current_path.name, reserved)
        reserved.add(destination)
        if current_path != destination:
            shutil.move(str(current_path), str(destination))
        folder_structure[folder].append(destination)

    return folder_structure


def resolve_preset_target_role(
    role: str,
    *,
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]] | None = None,
    role_target_mapping: Mapping[str, str] | None = None,
) -> str:
    """Map a detected content role to the closest preset routing role."""
    role_key = _normalize_role(role)
    if role_target_mapping:
        target = _mapping_value_for_role(role_key, role_target_mapping)
        if target is not None:
            return _canonical_target_role(target, track_templates)

    preset_family = _infer_preset_family(track_templates)
    if preset_family == "pop":
        if role_key in DRUM_ROLES:
            return _canonical_target_role("drums", track_templates)
        if role_key == "lead_vocal":
            return _canonical_target_role("lead_vocal", track_templates)
        if role_key == "backing_vocal":
            return _canonical_target_role("backing_vocal", track_templates)
        if role_key in {"vocals", "vocal"}:
            return _canonical_target_role("vocals", track_templates)
        if role_key in {"chinese_folk", "world_folk"}:
            return _canonical_target_role("instruments", track_templates)
        if role_key in POP_INSTRUMENT_ROLES:
            return _canonical_target_role(role_key, track_templates)
        return _canonical_target_role("other", track_templates)

    if preset_family == "classical":
        classical_mapping = {
            "strings": "strings",
            "woodwinds": "woodwinds",
            "brass": "brass",
            "percussion": "percussion",
            "piano": "piano",
            "keys": "piano",
            "harpsichord": "piano",
            "synth_keys": "piano",
        }
        target = classical_mapping.get(role_key)
        return _canonical_target_role(target, track_templates) if target is not None else role_key

    if preset_family == "atmos":
        if role_key in DRUM_ROLES:
            return _canonical_target_role("drums_bed", track_templates)
        if role_key in ORCHESTRAL_ROLES:
            return _canonical_target_role("orch_bed", track_templates)
        if role_key in PIANO_ROLES:
            return _canonical_target_role("piano_bed", track_templates)
        if role_key in SYNTH_ROLES:
            return _canonical_target_role("pad_bed", track_templates)
        if role_key in VOCAL_ROLES:
            return _canonical_target_role("vocals", track_templates)

    return role_key


def resolve_target_track(
    role: str,
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]] | None = None,
) -> str:
    """Resolve a classified role to a template destination track."""
    if not track_templates:
        return _fallback_target_for_role(role)

    role_key = role.strip().lower()
    template = track_templates.get(role_key)
    if template is None:
        template = _find_template_containing_role(role_key, track_templates)
    if template is None:
        return _fallback_target_for_role(role)

    destination = _template_value(template, "destination_track")
    if isinstance(destination, str) and destination.strip():
        return destination.strip()

    tracks = _template_value(template, "tracks")
    if isinstance(tracks, Sequence) and not isinstance(tracks, (str, bytes)) and tracks:
        first = tracks[0]
        if isinstance(first, str) and first.strip():
            return first.strip()

    return _fallback_target_for_role(role)


def _classify_audio_content(
    path: Path,
    audio_content_classifier: AudioContentClassifier | None,
) -> AudioContentResult | None:
    if audio_content_classifier is None:
        return None
    try:
        return audio_content_classifier.classify_file(path)
    except AudioClassifierError:
        return None


def _content_confidence_is_usable(
    result: AudioContentResult,
    audio_content_classifier: AudioContentClassifier | None,
) -> bool:
    source = _normalize_classifier_source(getattr(result, "source", ""))
    if source not in CONTENT_CLASSIFIER_SOURCES:
        return False
    threshold = getattr(audio_content_classifier, "confidence_threshold", DEFAULT_CONTENT_CONFIDENCE_THRESHOLD)
    try:
        return float(result.confidence) >= float(threshold)
    except (TypeError, ValueError):
        return False


def _format_content_confidence(confidence: float) -> str:
    return f"{float(confidence):.3g}"


def _normalize_classifier_source(source: str) -> str:
    normalized = str(source).strip().lower()
    return normalized if normalized in CONTENT_CLASSIFIER_SOURCES else "filename"


def _filename_role_clue(path: Path) -> str | None:
    normalized = _normalize_text(path.stem)
    if not normalized:
        return None
    tokens = [token for token in normalized.split() if token not in PLAYING_TECHNIQUE_TOKENS]
    first_token = tokens[0] if tokens else ""
    token_set = set(tokens)
    raw = path.stem.casefold()
    compact = re.sub(r"[^a-z0-9]+", "", raw)
    if re.search(r"(?:^|[^a-z0-9])b(?:v|gv)s?\d*(?:[^a-z0-9]|$)", raw) or re.search(
        r"(?:^|[^a-z0-9])b(?:v|gv)s?\d*[lr]?(?:[^a-z0-9]|$)", raw
    ):
        return "backing_vocal"

    for role, fragments in UNICODE_FILENAME_ROLE_ALIASES:
        if any(fragment in path.stem for fragment in fragments):
            return role

    for role, _token_aliases, phrase_aliases in FILENAME_ROLE_ALIASES:
        if any(normalized.startswith(phrase) or f" {phrase} " in f" {normalized} " for phrase in phrase_aliases):
            return role

    for role, token_aliases, phrase_aliases in FILENAME_ROLE_ALIASES:
        if first_token in token_aliases or token_set & set(token_aliases):
            return role
        compact_aliases = {re.sub(r"[^a-z0-9]+", "", alias) for alias in token_aliases + phrase_aliases}
        if compact in compact_aliases or any(compact.startswith(alias) for alias in compact_aliases if len(alias) >= 3):
            return role

    if compact.startswith(("fx", "sfx")):
        return "synth_fx"
    return None


def _roles_contradict(content_role: str, filename_role: str) -> bool:
    return _role_family(content_role) != _role_family(filename_role)


def _role_family(role: str) -> str:
    role_key = _normalize_role(role)
    if role_key in DRUM_ROLES:
        return "drums"
    if role_key in VOCAL_ROLES:
        return "vocals"
    if role_key in {"bass", "synth_bass"}:
        return "bass"
    if role_key in {"guitar", "rhythm_guitar", "lead_guitar", "electric_guitar", "acoustic_guitar"}:
        return "guitar"
    if role_key in {"piano", "harpsichord", "keys", "synth_keys"}:
        return "keys"
    if role_key in {"synth_pad", "synth_fx", "rise_hit"}:
        return role_key
    if role_key in {"chinese_folk", "world_folk"}:
        return role_key
    if role_key in {"strings", "woodwinds", "brass", "percussion"}:
        return role_key
    if role_key in {"other", UNKNOWN_ROLE}:
        return "other"
    return role_key


def _detected_detail_for_role(
    path: Path,
    role: str,
    content_result: AudioContentResult | None,
) -> str | None:
    if _normalize_role(role) != "solo":
        return None
    filename_detail = _solo_detail_from_text(path.stem)
    if filename_detail is not None:
        return filename_detail
    if content_result is None:
        return None
    for prediction in getattr(content_result, "top_predictions", ()) or ():
        detail = _solo_detail_from_text(str(getattr(prediction, "label", "")))
        if detail is not None:
            return detail
    content_role = _normalize_role(str(getattr(content_result, "detected_instrument", "")))
    if content_role not in {"solo", "strings", "vocals", "other", "unknown"}:
        return content_role
    return None


def _solo_detail_from_text(value: str) -> str | None:
    normalized = _normalize_text(value)
    if not normalized:
        return None
    padded = f" {normalized} "
    compact = re.sub(r"[^a-z0-9]+", "", normalized)
    for detail, aliases in SOLO_DETAIL_LABEL_ALIASES:
        for alias in aliases:
            alias_normalized = _normalize_text(alias)
            if f" {alias_normalized} " in padded or compact == re.sub(r"[^a-z0-9]+", "", alias_normalized):
                return detail
    return None


def _copy_content_result(content_result: AudioContentResult, **updates: Any) -> AudioContentResult:
    values = {
        "path": getattr(content_result, "path"),
        "detected_instrument": getattr(content_result, "detected_instrument"),
        "confidence": getattr(content_result, "confidence"),
        "suggested_filename": getattr(content_result, "suggested_filename", ""),
        "top_predictions": getattr(content_result, "top_predictions", ()),
        "source": getattr(content_result, "source", "cross_validated"),
    }
    values.update(updates)
    try:
        return type(content_result)(**values)
    except TypeError:
        from types import SimpleNamespace

        return SimpleNamespace(**values)


def _safe_float(value: Any, *, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clean_filename_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("._-")
    return cleaned


def _unique_destination(destination: Path, reserved: set[Path]) -> Path:
    candidate = destination
    index = 2
    while candidate.exists() or candidate in reserved:
        candidate = destination.with_name(f"{destination.stem}_{index}{destination.suffix}")
        index += 1
    return candidate


def _folder_for_role(role: str) -> str:
    role_key = _normalize_role(role)
    if role_key in DRUM_ROLES:
        return "Drums"
    if role_key in VOCAL_ROLES:
        return "Vocals"
    if role_key == UNKNOWN_ROLE or role_key == "other":
        return "Other"
    if role_key in POP_INSTRUMENT_ROLES or role_key in ORCHESTRAL_ROLES or role_key in PIANO_ROLES or role_key in SYNTH_ROLES:
        return "Instruments"
    return "Other"


def _mapping_value_for_role(role: str, role_target_mapping: Mapping[str, str]) -> str | None:
    for key, value in role_target_mapping.items():
        if _normalize_role(str(key)) == role:
            return str(value)
    return None


def _infer_preset_family(
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]] | None,
) -> str | None:
    if not track_templates:
        return None
    roles = {_normalize_role(role) for role in track_templates}
    if {"drum_bed", "orchestra_bed", "piano_bed"} & roles or {"drums_bed", "orch_bed", "pad_bed"} & roles:
        return "atmos"
    if {"strings", "woodwinds", "brass"} <= roles:
        return "classical"
    if {"drums", "vocals", "instruments"} <= roles:
        return "pop"
    return None


def _canonical_target_role(
    role: str,
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]] | None,
) -> str:
    role_key = _normalize_role(role)
    if not track_templates:
        return role_key
    template_roles = {_normalize_role(template_role) for template_role in track_templates}
    aliases = {
        "lead_vocal": ("lead_vocal", "vocals"),
        "backing_vocal": ("backing_vocal", "vocals"),
        "drums_bed": ("drums_bed", "drum_bed"),
        "orch_bed": ("orch_bed", "orchestra_bed"),
        "orchestra_bed": ("orchestra_bed", "orch_bed"),
        "pad_bed": ("pad_bed", "synth_pad"),
    }
    for candidate in aliases.get(role_key, (role_key,)):
        if candidate in template_roles:
            return candidate
    return role_key


@dataclass(frozen=True)
class _AudioMetadata:
    channel_count: int | None
    duration_seconds: float | None


def read_audio_metadata(path: str | Path) -> _AudioMetadata:
    """Read channel count and duration for supported audio files.

    WAV uses `wave`. AIFF and MP3 use small stdlib parsers so this module does
    not depend on media frameworks during dry-run classification.
    """
    audio_path = Path(path)
    suffix = audio_path.suffix.lower()
    if suffix == ".wav":
        return _read_wave_metadata(audio_path)
    if suffix in {".aif", ".aiff"}:
        return _read_aiff_metadata(audio_path)
    if suffix == ".mp3":
        return _read_mp3_metadata(audio_path)
    return _AudioMetadata(channel_count=None, duration_seconds=None)


def _read_wave_metadata(path: Path) -> _AudioMetadata:
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            framerate = handle.getframerate()
            frames = handle.getnframes()
    except (wave.Error, EOFError, OSError):
        return _AudioMetadata(channel_count=None, duration_seconds=None)
    duration = frames / framerate if framerate else None
    return _AudioMetadata(channel_count=channels, duration_seconds=duration)


def _read_aiff_metadata(path: Path) -> _AudioMetadata:
    try:
        with path.open("rb") as handle:
            if handle.read(4) != b"FORM":
                return _AudioMetadata(channel_count=None, duration_seconds=None)
            handle.read(4)
            form_type = handle.read(4)
            if form_type not in {b"AIFF", b"AIFC"}:
                return _AudioMetadata(channel_count=None, duration_seconds=None)

            while True:
                chunk_id = handle.read(4)
                if len(chunk_id) < 4:
                    break
                chunk_size_raw = handle.read(4)
                if len(chunk_size_raw) < 4:
                    break
                chunk_size = struct.unpack(">I", chunk_size_raw)[0]
                chunk_start = handle.tell()
                if chunk_id == b"COMM" and chunk_size >= 18:
                    raw = handle.read(18)
                    channels, frames, _sample_size = struct.unpack(">hIh", raw[:8])
                    sample_rate = _extended80_to_float(raw[8:18])
                    duration = frames / sample_rate if sample_rate else None
                    return _AudioMetadata(channel_count=channels, duration_seconds=duration)
                handle.seek(chunk_start + chunk_size + (chunk_size % 2))
    except (OSError, struct.error):
        return _AudioMetadata(channel_count=None, duration_seconds=None)
    return _AudioMetadata(channel_count=None, duration_seconds=None)


def _read_mp3_metadata(path: Path) -> _AudioMetadata:
    try:
        data = path.read_bytes()
    except OSError:
        return _AudioMetadata(channel_count=None, duration_seconds=None)

    offset = _skip_id3v2(data)
    for index in range(offset, max(offset, len(data) - 4)):
        header = data[index : index + 4]
        if len(header) < 4:
            break
        parsed = _parse_mp3_header(header)
        if parsed is None:
            continue
        channels, bitrate, sample_rate, padding = parsed
        frame_length = _mp3_frame_length(bitrate, sample_rate, padding)
        if frame_length:
            duration = (len(data) - index) * 8 / bitrate
        else:
            duration = None
        return _AudioMetadata(channel_count=channels, duration_seconds=duration)
    return _AudioMetadata(channel_count=None, duration_seconds=None)


def _detect_role(
    path: Path,
    classification_rules: Sequence[Mapping[str, Any]],
    manual_overrides: Mapping[str, str],
) -> tuple[str, str]:
    override = _manual_override_for_path(path, manual_overrides)
    if override is not None:
        return _normalize_role(override), "manual"

    normalized_stem = _normalize_text(path.stem)
    tokens = tuple(token for token in normalized_stem.split() if token not in PLAYING_TECHNIQUE_TOKENS)
    for rule in classification_rules:
        role = rule.get("role")
        if not isinstance(role, str) or not role.strip():
            continue
        match = rule.get("match", {})
        if not isinstance(match, Mapping):
            continue
        if _matches_names(normalized_stem, tokens, match.get("names", ())):
            return _normalize_role(role), "exact"
        if _matches_prefixes(tokens, match.get("prefixes", ())):
            return _normalize_role(role), "pattern"

    filename_role = _filename_role_clue(path)
    if filename_role is not None:
        return filename_role, "filename"

    return UNKNOWN_ROLE, "fallback"


def _manual_override_for_path(path: Path, overrides: Mapping[str, str]) -> str | None:
    candidates = {str(path), path.name, path.stem, str(path.resolve())}
    for key, role in overrides.items():
        if key in candidates:
            return role
    return None


def _matches_names(normalized_stem: str, tokens: Sequence[str], names: Any) -> bool:
    if not isinstance(names, Sequence) or isinstance(names, (str, bytes)):
        return False
    token_set = set(tokens)
    for name in names:
        if not isinstance(name, str) or not name.strip():
            continue
        normalized_name = _normalize_text(name)
        if normalized_name == normalized_stem:
            return True
        if " " not in normalized_name and normalized_name in token_set:
            return True
        if f" {normalized_name} " in f" {normalized_stem} ":
            return True
    return False


def _matches_prefixes(tokens: Sequence[str], prefixes: Any) -> bool:
    if not isinstance(prefixes, Sequence) or isinstance(prefixes, (str, bytes)):
        return False
    for prefix in prefixes:
        if not isinstance(prefix, str) or not prefix.strip():
            continue
        normalized_prefix = _normalize_text(prefix)
        if any(token.startswith(normalized_prefix) for token in tokens):
            return True
    return False


def _find_template_containing_role(
    role_key: str,
    track_templates: Mapping[str, TrackTemplate | Mapping[str, Any]],
) -> TrackTemplate | Mapping[str, Any] | None:
    for template_role, template in track_templates.items():
        haystack = " ".join((str(template_role), _template_track_text(template))).lower()
        if role_key in haystack or role_key.rstrip("s") in haystack:
            return template
    return None


def _template_value(template: TrackTemplate | Mapping[str, Any], field: str) -> Any:
    if isinstance(template, Mapping):
        return template.get(field)
    return getattr(template, field)


def _template_track_text(template: TrackTemplate | Mapping[str, Any]) -> str:
    tracks = _template_value(template, "tracks")
    if not isinstance(tracks, Sequence) or isinstance(tracks, (str, bytes)):
        return ""
    return " ".join(item for item in tracks if isinstance(item, str))


def _fallback_target_for_role(role: str) -> str:
    if role == UNKNOWN_ROLE:
        return UNKNOWN_TARGET_TRACK
    return role.replace("_", " ").title()


def _normalize_role(role: str) -> str:
    return role.strip().lower().replace(" ", "_")


def _normalize_text(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", value.casefold())
    return re.sub(r"\s+", " ", normalized).strip()


def _skip_id3v2(data: bytes) -> int:
    if len(data) < 10 or data[:3] != b"ID3":
        return 0
    size = 0
    for byte in data[6:10]:
        size = (size << 7) | (byte & 0x7F)
    return 10 + size


def _parse_mp3_header(header: bytes) -> tuple[int, int, int, int] | None:
    value = int.from_bytes(header, "big")
    if (value & 0xFFE00000) != 0xFFE00000:
        return None

    version_id = (value >> 19) & 0b11
    layer_id = (value >> 17) & 0b11
    bitrate_index = (value >> 12) & 0b1111
    sample_rate_index = (value >> 10) & 0b11
    padding = (value >> 9) & 0b1
    channel_mode = (value >> 6) & 0b11
    if version_id == 0b01 or layer_id == 0 or bitrate_index in {0, 0b1111} or sample_rate_index == 0b11:
        return None

    bitrate = _mp3_bitrate(version_id, layer_id, bitrate_index)
    sample_rate = _mp3_sample_rate(version_id, sample_rate_index)
    if bitrate is None or sample_rate is None:
        return None
    channels = 1 if channel_mode == 0b11 else 2
    return channels, bitrate, sample_rate, padding


def _mp3_bitrate(version_id: int, layer_id: int, index: int) -> int | None:
    # Values are kbps from the MPEG tables; return bits per second.
    tables = {
        (0b11, 0b11): (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
        (0b11, 0b10): (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
        (0b11, 0b01): (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
        (0b10, 0b11): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
        (0b10, 0b10): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        (0b10, 0b01): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        (0b00, 0b11): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
        (0b00, 0b10): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        (0b00, 0b01): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    }
    table = tables.get((version_id, layer_id))
    if table is None or index >= len(table):
        return None
    return table[index] * 1000


def _mp3_sample_rate(version_id: int, index: int) -> int | None:
    rates = {
        0b11: (44100, 48000, 32000),
        0b10: (22050, 24000, 16000),
        0b00: (11025, 12000, 8000),
    }
    table = rates.get(version_id)
    if table is None or index >= len(table):
        return None
    return table[index]


def _mp3_frame_length(bitrate: int, sample_rate: int, padding: int) -> int | None:
    if not sample_rate:
        return None
    return int((144 * bitrate) / sample_rate + padding)


def _extended80_to_float(raw: bytes) -> float | None:
    if len(raw) != 10:
        return None
    exponent = ((raw[0] & 0x7F) << 8) | raw[1]
    mantissa = int.from_bytes(raw[2:], "big")
    if exponent == 0 and mantissa == 0:
        return 0.0
    if exponent == 0x7FFF:
        return None
    return mantissa * (2.0 ** (exponent - 16383 - 63))
