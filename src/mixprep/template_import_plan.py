"""Plan audio placement from a captured Pro Tools template index."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from mixprep.classify_files import ClassifiedAudioFile
from mixprep.template_index import TemplateIndexError


AUDIO_TRACK_TYPES = {"TType_Audio", "TType_Instrument"}
RECEIVER_TRACK_TYPES = {"TType_Aux", "TType_RoutingFolder"}
ORGANIZATION_TRACK_TYPES = {"TType_BasicFolder"}
TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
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
        "accent",
        "accents",
    }
)


@dataclass(frozen=True)
class PlannedTemplateImport:
    """One source file mapped onto a template action."""

    source_path: Path
    detected_role: str
    detected_detail: str | None
    channel_count: int | None
    action: str
    target_track_name: str | None
    parent_folder_name: str | None
    target_folder_name: str | None
    target_folder_action: str | None
    create_track_name: str | None
    create_track_format: str | None
    route_signalpath_id: str | None
    route_reference_track_name: str | None
    route_signalpath_source: str | None
    create_after_track_name: str | None
    pan_position: int | None
    pan_rule: str | None
    confidence: str
    score: int
    reasons: tuple[str, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class TemplateImportPlan:
    """A complete dry-run import placement plan for a template index."""

    label: str
    imports: tuple[PlannedTemplateImport, ...]
    available_existing_target_count: int
    receiver_candidate_count: int
    warnings: tuple[str, ...] = ()

    @property
    def existing_track_count(self) -> int:
        """Number of imports assigned to existing empty audio tracks."""
        return sum(1 for item in self.imports if item.action == "use_existing_track")

    @property
    def create_track_count(self) -> int:
        """Number of imports that require creating new audio tracks."""
        return sum(1 for item in self.imports if item.action == "create_audio_track")


def plan_template_imports(
    template_index: Mapping[str, Any],
    audio_files: Sequence[ClassifiedAudioFile],
) -> TemplateImportPlan:
    """Map classified audio files onto existing template slots or route targets.

    The planner is deliberately read-only. It never assumes a template family:
    it scores track names, parent folders, channel counts, and captured routing
    facts, then emits warnings when the template evidence is incomplete.
    """
    tracks = template_index.get("tracks")
    if not isinstance(tracks, list):
        raise TemplateIndexError("Template index must include a 'tracks' list.")

    normalized = [track for track in tracks if isinstance(track, Mapping)]
    existing_targets = [_target(track) for track in normalized if _is_available_audio_target(track)]
    global_music_route = _global_music_route_signalpath(normalized)
    folder_names = _folder_names(normalized)
    folder_child_anchors = _folder_child_anchors(normalized)
    receivers = [
        _receiver(
            track,
            normalized,
            global_music_route=global_music_route,
            folder_child_anchors=folder_child_anchors,
        )
        for track in normalized
        if _is_receiver_candidate(track)
    ]
    use_generated_routing_folders = not normalized
    warnings = _index_warnings(template_index, normalized)
    used_tracks: set[str] = set()
    used_stereo_pair_sides: dict[str, set[str]] = {}
    used_create_names: set[str] = set()
    imports: list[PlannedTemplateImport] = []
    rhythm_guitar_create_count = 0

    for audio_file in audio_files:
        target = _best_target(audio_file, existing_targets, used_tracks, used_stereo_pair_sides)
        if (
            target is not None
            and target["score"] >= 5
            and _has_semantic_match(target)
            and _target_channel_compatible(audio_file, target)
        ):
            _mark_target_used(audio_file, target, used_tracks, used_stereo_pair_sides)
            imports.append(_planned_existing(audio_file, target))
            continue

        role = _normalize_role(audio_file.detected_role)
        receiver = _main_pair_receiver(audio_file, receivers)
        if receiver is None:
            receiver = _section_pair_main_receiver(audio_file, receivers)
        if receiver is None:
            receiver = None if role == "main_pair" else _preferred_role_receiver(audio_file, receivers)
        if receiver is None:
            receiver = None if role == "main_pair" else _best_receiver(audio_file, receivers)
        if not _usable_receiver_match(receiver):
            receiver = _global_fallback_receiver(
                audio_file,
                global_music_route,
                folder_names=folder_names,
                folder_child_anchors=folder_child_anchors,
                preferred_folder=receiver,
            )
        if receiver is None and use_generated_routing_folders:
            receiver = _generated_routing_folder_receiver(audio_file)
        if receiver is None and role != "main_pair":
            receiver = _session_default_folder_receiver(
                audio_file,
                folder_names=folder_names,
                folder_child_anchors=folder_child_anchors,
            )
        receiver = _with_semantic_folder_override(
            audio_file,
            receiver,
            folder_names=folder_names,
            folder_child_anchors=folder_child_anchors,
        )
        pan_position, pan_rule = _pan_for_created_audio(audio_file, rhythm_guitar_create_count)
        if _normalize_role(audio_file.detected_role) == "rhythm_guitar" and pan_rule == "rhythm_guitar_pair":
            rhythm_guitar_create_count += 1
        imports.append(
            _planned_create(
                audio_file,
                receiver,
                pan_position=pan_position,
                pan_rule=pan_rule,
                used_create_names=used_create_names,
            )
        )

    return TemplateImportPlan(
        label=_string(template_index.get("label")) or "unknown",
        imports=tuple(imports),
        available_existing_target_count=len(existing_targets),
        receiver_candidate_count=len(receivers),
        warnings=tuple(warnings),
    )


def template_import_plan_to_dict(plan: TemplateImportPlan) -> dict[str, Any]:
    """Serialize a template import plan for CLI JSON output."""
    return {
        "label": plan.label,
        "summary": {
            "import_count": len(plan.imports),
            "existing_track_count": plan.existing_track_count,
            "create_track_count": plan.create_track_count,
            "available_existing_target_count": plan.available_existing_target_count,
            "receiver_candidate_count": plan.receiver_candidate_count,
        },
        "warnings": list(plan.warnings),
        "imports": [
            {
                "source_path": str(item.source_path),
                "detected_role": item.detected_role,
                "detected_detail": item.detected_detail,
                "channel_count": item.channel_count,
                "action": item.action,
                "target_track_name": item.target_track_name,
                "parent_folder_name": item.parent_folder_name,
                "target_folder_name": item.target_folder_name,
                "target_folder_action": item.target_folder_action,
                "create_track_name": item.create_track_name,
                "create_track_format": item.create_track_format,
                "route_signalpath_id": item.route_signalpath_id,
                "route_reference_track_name": item.route_reference_track_name,
                "route_signalpath_source": item.route_signalpath_source,
                "create_after_track_name": item.create_after_track_name,
                "pan_position": item.pan_position,
                "pan_rule": item.pan_rule,
                "confidence": item.confidence,
                "score": item.score,
                "reasons": list(item.reasons),
                "warnings": list(item.warnings),
            }
            for item in plan.imports
        ],
    }


def _planned_existing(audio_file: ClassifiedAudioFile, target: Mapping[str, Any]) -> PlannedTemplateImport:
    warnings = []
    if not _string(target.get("main_output_signalpath_id")):
        warnings.append("target_track_has_no_captured_output")
    return PlannedTemplateImport(
        source_path=audio_file.path,
        detected_role=audio_file.detected_role,
        detected_detail=audio_file.detected_detail,
        channel_count=audio_file.channel_count,
        action="use_existing_track",
        target_track_name=_string(target.get("name")),
        parent_folder_name=_string(target.get("parent_folder_name")) or None,
        target_folder_name=_string(target.get("parent_folder_name")) or None,
        target_folder_action="use_existing_folder" if _string(target.get("parent_folder_name")) else None,
        create_track_name=None,
        create_track_format=None,
        route_signalpath_id=_string(target.get("main_output_signalpath_id")) or None,
        route_reference_track_name=_string(target.get("name")) or None,
        route_signalpath_source="existing_track_main_output",
        create_after_track_name=None,
        pan_position=None,
        pan_rule=None,
        confidence=_confidence(int(target.get("score") or 0), warnings),
        score=int(target.get("score") or 0),
        reasons=tuple(str(reason) for reason in target.get("reasons", ()) if str(reason)),
        warnings=tuple(warnings),
    )


def _planned_create(
    audio_file: ClassifiedAudioFile,
    receiver: Mapping[str, Any] | None,
    *,
    pan_position: int | None,
    pan_rule: str | None,
    used_create_names: set[str],
) -> PlannedTemplateImport:
    warnings = []
    if receiver is None:
        warnings.append("no_receiver_candidate_found")
    elif not _string(receiver.get("route_signalpath_id")) and _string(receiver.get("route_signalpath_source")) not in {
        "session_default_output",
        "ui_main_aux_input_bus",
        "ui_named_output_bus",
    }:
        warnings.append("receiver_has_no_captured_output")
    elif (
        _string(receiver.get("target_folder_action")) == "use_existing_folder"
        and _string(receiver.get("target_folder_name"))
        and not bool(receiver.get("folder_child_anchor_available"))
    ):
        warnings.append("empty_folder_requires_ui_nesting")
    score = int(receiver.get("score") or 0) if receiver is not None else 0
    return PlannedTemplateImport(
        source_path=audio_file.path,
        detected_role=audio_file.detected_role,
        detected_detail=audio_file.detected_detail,
        channel_count=audio_file.channel_count,
        action="create_audio_track",
        target_track_name=None,
        parent_folder_name=_create_folder_name(audio_file, receiver),
        target_folder_name=_create_folder_name(audio_file, receiver),
        target_folder_action=_create_folder_action(audio_file, receiver),
        create_track_name=_import_track_name(audio_file, used_create_names),
        create_track_format=_format_for_audio(audio_file),
        route_signalpath_id=(_string(receiver.get("route_signalpath_id")) or None) if receiver else None,
        route_reference_track_name=(
            _string(receiver.get("route_reference_track_name")) or _string(receiver.get("name"))
        )
        if receiver
        else None,
        route_signalpath_source=_string(receiver.get("route_signalpath_source")) if receiver else None,
        create_after_track_name=_create_after_track_name(audio_file, receiver),
        pan_position=pan_position,
        pan_rule=pan_rule,
        confidence=_confidence(score, warnings),
        score=score,
        reasons=tuple(_create_reasons(receiver)),
        warnings=tuple(warnings),
    )


def _create_reasons(receiver: Mapping[str, Any] | None) -> list[str]:
    reasons = [str(reason) for reason in (receiver or {}).get("reasons", ()) if str(reason)]
    source = _string((receiver or {}).get("route_signalpath_source"))
    if source:
        reasons.append(f"route_source:{source}")
    return list(dict.fromkeys(reasons))


def _generated_routing_folder_receiver(audio_file: ClassifiedAudioFile) -> dict[str, Any]:
    folder_name = _default_folder_name_for_audio(audio_file)
    if _normalize_role(audio_file.detected_role) in {"unknown", "other"}:
        folder_name = "Other"
    return {
        "name": None,
        "target_folder_name": folder_name,
        "target_folder_action": "create_routing_folder",
        "route_signalpath_id": None,
        "route_reference_track_name": folder_name,
        "route_signalpath_source": "ui_named_output_bus",
        "create_after_track_name": folder_name,
        "score": 1,
        "reasons": ("empty_template_generated_routing_folder",),
        "folder_child_anchor_available": True,
    }


def _session_default_folder_receiver(
    audio_file: ClassifiedAudioFile,
    *,
    folder_names: set[str],
    folder_child_anchors: Mapping[str, str],
) -> dict[str, Any]:
    folder_name = _default_folder_name_for_audio(audio_file)
    if _normalize_role(audio_file.detected_role) in {"unknown", "other"}:
        folder_name = "Other"
    folder_action = "use_existing_folder" if folder_name in folder_names else "create_routing_folder"
    folder_child_anchor = folder_child_anchors.get(folder_name)
    return {
        "name": folder_name,
        "target_folder_name": folder_name,
        "target_folder_action": folder_action,
        "route_signalpath_id": None,
        "route_reference_track_name": folder_name,
        "route_signalpath_source": "session_default_output" if folder_action == "use_existing_folder" else "ui_named_output_bus",
        "create_after_track_name": folder_child_anchor or folder_name,
        "score": 1,
        "reasons": ("session_default_folder_fallback",),
        "folder_child_anchor_available": bool(folder_child_anchor),
    }


def _create_folder_name(audio_file: ClassifiedAudioFile, receiver: Mapping[str, Any] | None) -> str | None:
    if receiver is not None:
        return _string(receiver.get("target_folder_name")) or _string(receiver.get("name")) or None
    if _normalize_role(audio_file.detected_role) not in {"unknown", "other"}:
        return _default_folder_name_for_audio(audio_file)
    return None


def _create_folder_action(audio_file: ClassifiedAudioFile, receiver: Mapping[str, Any] | None) -> str | None:
    if receiver is not None:
        return _string(receiver.get("target_folder_action")) or None
    if _normalize_role(audio_file.detected_role) not in {"unknown", "other"}:
        return "create_basic_folder"
    return None


def _create_after_track_name(audio_file: ClassifiedAudioFile, receiver: Mapping[str, Any] | None) -> str | None:
    if receiver is not None:
        return _string(receiver.get("create_after_track_name")) or _string(receiver.get("target_folder_name")) or _string(receiver.get("name")) or None
    return None


def _pan_for_created_audio(audio_file: ClassifiedAudioFile, rhythm_guitar_create_count: int) -> tuple[int | None, str | None]:
    if (audio_file.channel_count or 1) > 1:
        return None, None
    explicit = _pan_from_name(audio_file.path.stem)
    if explicit is not None:
        return explicit, "filename_position"
    if _normalize_role(audio_file.detected_role) == "rhythm_guitar":
        return (-100 if rhythm_guitar_create_count % 2 == 0 else 100), "rhythm_guitar_pair"
    return 0, "default_front_center"


def _pan_from_name(value: str) -> int | None:
    tokens = _ordered_tokens(value)
    for token in tokens:
        token_lower = token.lower()
        for prefix in ("decca", "stlr", "ab", "main", "ortf", "xy", "ms", "blumlein", "nos", "din"):
            if token_lower == f"{prefix}l":
                return -100
            if token_lower == f"{prefix}c":
                return 0
            if token_lower == f"{prefix}r":
                return 100
        if token_lower == "ll":
            return -100
        if token_lower == "lc":
            return -50
        if token_lower == "c":
            return 0
        if token_lower == "rc":
            return 50
        if token_lower == "rr":
            return 100
        if re.fullmatch(r"\d+l", token_lower):
            return -100
        if re.fullmatch(r"\d+r", token_lower):
            return 100
        if token_lower == "l":
            return -100
        if token_lower == "r":
            return 100
    compact = re.sub(r"[^a-z0-9]+", "", value.lower())
    for prefix in ("decca", "stlr", "ab", "main", "ortf", "xy", "ms", "blumlein", "nos", "din"):
        if compact.endswith(f"{prefix}l"):
            return -100
        if compact.endswith(f"{prefix}c"):
            return 0
        if compact.endswith(f"{prefix}r"):
            return 100
    if re.fullmatch(r"(strings?|str|st|woodwinds?|ww|brass|bs|percussion|perc|prec)[lr]", compact):
        return -100 if compact.endswith("l") else 100
    return None


def _ordered_tokens(value: str) -> list[str]:
    return [match.group(0) for match in TOKEN_RE.finditer(value.replace("_", " "))]


def _with_semantic_folder_override(
    audio_file: ClassifiedAudioFile,
    receiver: Mapping[str, Any] | None,
    *,
    folder_names: set[str],
    folder_child_anchors: Mapping[str, str],
) -> Mapping[str, Any] | None:
    role = _normalize_role(audio_file.detected_role)
    if receiver is None or role not in {"harpsichord", "main_pair", "solo"}:
        return receiver
    if role == "main_pair" and _string(receiver.get("route_signalpath_source")) in {
        "ui_main_aux_input_bus",
        "ui_named_output_bus",
    }:
        return receiver
    if role == "main_pair" and _string(receiver.get("route_signalpath_id")):
        return receiver
    folder_name = _default_folder_name_for_audio(audio_file)
    if not folder_name or folder_name == _string(receiver.get("target_folder_name")) or folder_name == _string(receiver.get("name")):
        return receiver
    updated = dict(receiver)
    updated["target_folder_name"] = folder_name
    updated["target_folder_action"] = "use_existing_folder" if folder_name in folder_names else "create_basic_folder"
    updated["create_after_track_name"] = folder_child_anchors.get(folder_name) or folder_name
    updated["folder_child_anchor_available"] = bool(folder_child_anchors.get(folder_name))
    return updated


def _main_pair_receiver(
    audio_file: ClassifiedAudioFile,
    receivers: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    if _normalize_role(audio_file.detected_role) != "main_pair":
        return None
    source_tokens = _semantic_source_tokens(audio_file.path.stem)
    preferred_pass = _main_pair_pass_alias(audio_file.path.stem)
    scored: list[dict[str, Any]] = []
    for receiver in receivers:
        if _string(receiver.get("route_signalpath_source")) not in {"child_audio_outputs", "child_main_receiver_output", "sibling_audio_outputs"}:
            continue
        name = _string(receiver.get("name"))
        parent = _string(receiver.get("parent_folder_name"))
        haystack = _track_haystack(receiver)
        format_match = bool((source_tokens | _recording_format_aliases(source_tokens)) & haystack)
        if not (_is_main_pair_main_receiver_name(name) or format_match):
            continue
        score = 0
        reasons: list[str] = []
        if source_tokens & haystack:
            score += 10
            reasons.append("main_pair_format_match")
        if _recording_format_aliases(source_tokens) & haystack:
            score += 10
            reasons.append("main_pair_format_alias_match")
        if _is_main_like_receiver_name(name):
            score += 10
            reasons.append("main_pair_main_receiver")
        if preferred_pass and _normalize_role(parent) == preferred_pass:
            score += 10
            reasons.append(f"main_pair_pass:{preferred_pass}")
        elif preferred_pass:
            score -= 12
            reasons.append("main_pair_pass_mismatch")
        elif _normalize_role(parent) == "first":
            score += 4
            reasons.append("main_pair_default_first")
        if parent and (_recording_format_aliases(source_tokens) & _tokenize(parent)):
            score += 6
            reasons.append("main_pair_parent_format_match")
        input_bus_name = _string(receiver.get("ui_main_input")) or _string(receiver.get("route_input_bus_name"))
        if score >= 8 and (
            _string(receiver.get("route_signalpath_id")) or input_bus_name or _string(receiver.get("name"))
        ):
            candidate = dict(receiver)
            candidate["route_signalpath_id"] = None
            if input_bus_name:
                candidate["route_signalpath_source"] = "ui_main_aux_input_bus"
                candidate["route_reference_track_name"] = input_bus_name
                reasons.append("main_pair_aux_input_bus")
            else:
                candidate["route_signalpath_source"] = "ui_named_output_bus"
                candidate["route_reference_track_name"] = name
                reasons.append("main_pair_route_to_track")
            candidate["score"] = score
            candidate["reasons"] = tuple(reasons)
            scored.append(candidate)
    return max(scored, key=lambda item: (int(item["score"]), _specificity(item))) if scored else None


def _section_pair_main_receiver(
    audio_file: ClassifiedAudioFile,
    receivers: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    role = _normalize_role(audio_file.detected_role)
    if role not in {"strings", "woodwinds", "brass", "percussion"}:
        return None
    if _section_pair_side(audio_file) is None:
        return None
    source_tokens = _semantic_source_tokens(audio_file.path.stem)
    if _orchestral_part_aliases(source_tokens):
        return None
    section_tokens = _section_folder_tokens(role)
    scored: list[dict[str, Any]] = []
    for receiver in receivers:
        name = _string(receiver.get("name"))
        if not _is_main_pair_main_receiver_name(name):
            continue
        haystack = _track_haystack(receiver)
        folder_tokens = _tokenize(_string(receiver.get("target_folder_name"))) | _tokenize(_string(receiver.get("parent_folder_name")))
        if not (section_tokens & (haystack | folder_tokens)):
            continue
        candidate = dict(receiver)
        candidate["route_signalpath_id"] = None
        candidate["route_signalpath_source"] = "ui_named_output_bus"
        candidate["route_reference_track_name"] = name
        score = 26 + len(section_tokens & (haystack | folder_tokens))
        candidate["score"] = score
        candidate["reasons"] = tuple(
            [*candidate.get("reasons", ()), "section_pair_main_receiver", f"section_pair_role:{role}"]
        )
        scored.append(candidate)
    return max(scored, key=lambda item: (int(item["score"]), _specificity(item))) if scored else None


def _section_folder_tokens(role: str) -> set[str]:
    if role == "strings":
        return {"strings", "string", "st", "frist", "first", "double", "trible"}
    if role == "woodwinds":
        return {"ww", "woodwind", "woodwinds"}
    if role == "brass":
        return {"brass", "bs"}
    if role == "percussion":
        return {"prec", "perc", "percussion"}
    return set()


def _preferred_role_receiver(
    audio_file: ClassifiedAudioFile,
    receivers: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    role = _normalize_role(audio_file.detected_role)
    source_tokens = _semantic_source_tokens(audio_file.path.stem)
    preferred_names: tuple[str, ...] = ()
    if role == "strings":
        pop_name = _string_pass_folder_name(audio_file.path.stem)
        classical_name = {"First": "ST_Frist", "Double": "ST_Double", "Trible": "ST_Trible"}[pop_name]
        preferred_names = (classical_name, pop_name, "Strings")
    elif role == "brass":
        pass_name = _string_pass_folder_name(audio_file.path.stem)
        classical_name = {"First": "BS_Frist", "Double": "BS_Double", "Trible": "BS_Trible"}[pass_name]
        preferred_names = (classical_name, "Brass")
    elif role == "percussion":
        preferred_names = ("Prec", "Perc", "Percussion", "Prec_Bed", "Perc_Bed", "Percussion_Bed")
    elif role == "woodwinds":
        pass_name = _string_pass_folder_name(audio_file.path.stem)
        classical_name = {"First": "WW_Frist", "Double": "WW_Double", "Trible": "WW_Trible"}[pass_name]
        preferred_names = (classical_name, "WW")
    elif role == "backing_vocal":
        preferred_names = ("BV", "BGV", "Backing Vocal", "Backing Vocals")
    elif role == "lead_vocal":
        preferred_names = ("LV", "Lead Vocal", "Lead Vocals")
    elif role == "synth_fx":
        preferred_names = ("FX", "SFX")
    elif role == "rise_hit":
        preferred_names = ("R&H", "Rise & Hit", "RiseHit", "Hit")
    elif role in {"unknown", "other"}:
        preferred_names = ("Other",)
    elif role == "drums" and (source_tokens & {"cymbal", "cymbals", "cym", "loop"}):
        preferred_names = ("Drum",)
    if not preferred_names:
        return None
    for preferred_name in preferred_names:
        for receiver in receivers:
            if _preferred_receiver_name_matches(receiver, preferred_name):
                candidate = dict(receiver)
                candidate["score"] = max(int(candidate.get("score") or 0), 20)
                candidate["reasons"] = tuple([*candidate.get("reasons", ()), f"preferred_role_receiver:{preferred_name}"])
                return candidate
    return None


def _preferred_receiver_name_matches(receiver: Mapping[str, Any], preferred_name: str) -> bool:
    normalized_preferred = _normalize_role(preferred_name)
    names = {
        _normalize_role(_string(receiver.get("name"))),
        _normalize_role(_string(receiver.get("target_folder_name"))),
        _normalize_role(_string(receiver.get("parent_folder_name"))),
    }
    if normalized_preferred in names:
        return True
    if normalized_preferred == "bv":
        return any(name.startswith(("bv", "bgv")) for name in names)
    if normalized_preferred == "lv":
        return any(name.startswith("lv") for name in names)
    if normalized_preferred in {"fx", "sfx"}:
        return any(name in {"fx", "sfx"} or name.startswith(("fx_", "sfx_")) for name in names)
    if normalized_preferred in {"r_h", "rise_hit", "risehit", "hit"}:
        return any(name in {"r_h", "rise_hit", "risehit"} or ("rise" in name and "hit" in name) for name in names)
    return False


def _string_pass_folder_name(value: str) -> str:
    pass_alias = _main_pair_pass_alias(value)
    if pass_alias == "double":
        return "Double"
    if pass_alias == "trible":
        return "Trible"
    return "First"


def _is_main_pair_main_receiver_name(name: str) -> bool:
    tokens = _tokenize(name)
    return "main" in tokens and "amb" not in tokens


def _main_pair_pass_alias(value: str) -> str | None:
    tokens = _ordered_tokens(value)
    lower_tokens = [token.lower() for token in tokens]
    explicit = _orchestral_pass_alias(set(lower_tokens))
    if explicit in {"double", "trible"}:
        return explicit
    return None


def _best_target(
    audio_file: ClassifiedAudioFile,
    targets: Sequence[Mapping[str, Any]],
    used_tracks: set[str],
    used_stereo_pair_sides: Mapping[str, set[str]],
) -> dict[str, Any] | None:
    scored = []
    for target in targets:
        if _target_already_used(audio_file, target, used_tracks, used_stereo_pair_sides):
            continue
        if _target_is_forbidden_for_source(audio_file, target):
            continue
        score, reasons = _score_track(audio_file, target)
        if score <= 0:
            continue
        candidate = dict(target)
        candidate["score"] = score
        candidate["reasons"] = reasons
        scored.append(candidate)
    return max(scored, key=lambda item: (int(item["score"]), _specificity(item))) if scored else None


def _target_already_used(
    audio_file: ClassifiedAudioFile,
    target: Mapping[str, Any],
    used_tracks: set[str],
    used_stereo_pair_sides: Mapping[str, set[str]],
) -> bool:
    name = _string(target.get("name"))
    side = _stereo_pair_side(audio_file)
    if name and side is not None and int(target.get("channel_count") or 0) == 2:
        used_sides = used_stereo_pair_sides.get(name, set())
        if side in used_sides or len(used_sides) >= 2:
            return True
        if name not in used_tracks and used_sides:
            return False
    if name not in used_tracks:
        return False
    if side is None or int(target.get("channel_count") or 0) != 2:
        return True
    used_sides = used_stereo_pair_sides.get(name, set())
    return side in used_sides or len(used_sides) >= 2


def _mark_target_used(
    audio_file: ClassifiedAudioFile,
    target: Mapping[str, Any],
    used_tracks: set[str],
    used_stereo_pair_sides: dict[str, set[str]],
) -> None:
    name = _string(target.get("name"))
    side = _stereo_pair_side(audio_file)
    if name and side is not None and int(target.get("channel_count") or 0) == 2:
        used_sides = used_stereo_pair_sides.setdefault(name, set())
        used_sides.add(side)
        if len(used_sides) < 2:
            return
    if name:
        used_tracks.add(name)


def _best_receiver(
    audio_file: ClassifiedAudioFile,
    receivers: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    scored = []
    for receiver in receivers:
        if _receiver_is_forbidden_for_source(audio_file, receiver):
            continue
        score, reasons = _score_track(audio_file, receiver)
        if score <= 0:
            continue
        candidate = dict(receiver)
        candidate["score"] = score
        candidate["reasons"] = reasons
        scored.append(candidate)
    return max(scored, key=lambda item: (int(item["score"]), _specificity(item))) if scored else None


CHANNEL_POSITION_TOKENS = frozenset({"l", "r", "c"})
EFFECT_RETURN_TOKENS = frozenset(
    {
        "chamber",
        "delay",
        "echo",
        "er",
        "hall",
        "plate",
        "reverb",
        "room",
        "slap",
        "spring",
        "tail",
        "verb",
    }
)


def _score_track(audio_file: ClassifiedAudioFile, track: Mapping[str, Any]) -> tuple[int, tuple[str, ...]]:
    role = _normalize_role(audio_file.detected_role)
    target = _normalize_role(audio_file.target_track)
    source_tokens = _semantic_source_tokens(audio_file.path.stem)
    haystack = _track_haystack(track)
    score = 0
    reasons: list[str] = []

    if audio_file.channel_count is not None and int(track.get("channel_count") or 0) == audio_file.channel_count:
        score += 3
        reasons.append("channel_count_match")
    elif audio_file.channel_count is not None and int(track.get("channel_count") or 0) not in {0, audio_file.channel_count}:
        score -= 2
        reasons.append("channel_count_mismatch")

    semantic_role_tokens = _role_tokens(role)
    if role != "unknown" and target not in {"other", "unknown"}:
        semantic_role_tokens |= _role_tokens(target)
    for token in semantic_role_tokens:
        if token and token in haystack:
            score += 4
            reasons.append(f"role_token:{token}")

    for token in sorted(source_tokens & haystack):
        score += 7
        reasons.append(f"source_token:{token}")

    source_part_aliases = _orchestral_part_aliases(source_tokens)
    track_part_aliases = _orchestral_part_aliases(haystack)
    for alias in sorted(source_part_aliases & haystack):
        score += 14
        reasons.append(f"source_part:{alias}")
    if source_part_aliases and track_part_aliases and source_part_aliases & track_part_aliases:
        score += 14
        reasons.append("orchestral_part_match")

    explicit_pass_aliases = _explicit_pass_aliases(_tokenize(audio_file.path.stem))
    source_alias_hits = sorted(((_aliases_for_tokens(source_tokens) | explicit_pass_aliases) - source_tokens) & haystack)
    for alias in source_alias_hits:
        score += 7
        reasons.append(f"source_alias:{alias}")

    alias_hits = sorted(_role_aliases(role) & haystack)
    for alias in alias_hits:
        score += 3
        reasons.append(f"role_alias:{alias}")
    if role == "rise_hit" and _track_has_rise_hit_name(track):
        score += 24
        reasons.append("rise_hit_track_match")

    parent = _normalize_role(_string(track.get("parent_folder_name")))
    if parent and not _is_child_main_like_receiver(track) and (_role_aliases(role) & _tokenize(parent)):
        score += 3
        reasons.append("parent_folder_role_match")
    elif parent and _string(track.get("type")) in AUDIO_TRACK_TYPES and role in {"main_pair", "solo"}:
        score -= 20
        reasons.append("parent_folder_role_mismatch")

    if _looks_effect_return_track(track):
        score -= 12
        reasons.append("effect_return_not_import_receiver")

    if _string(track.get("route_signalpath_id")) or _string(track.get("main_output_signalpath_id")):
        score += 1
        reasons.append("route_available")
    elif _string(track.get("ui_main_output")).lower() == "no output":
        score -= 3
        reasons.append("ui_reports_no_output")
    if _string(track.get("type")) in ORGANIZATION_TRACK_TYPES:
        score -= 2
        reasons.append("organization_folder_fallback")

    return score, tuple(dict.fromkeys(reasons))


def _is_child_main_like_receiver(track: Mapping[str, Any]) -> bool:
    return (
        _string(track.get("type")) in RECEIVER_TRACK_TYPES
        and bool(_string(track.get("parent_folder_name")))
        and _is_main_like_receiver_name(_string(track.get("name")))
    )


def _looks_effect_return_track(track: Mapping[str, Any]) -> bool:
    if _string(track.get("type")) not in RECEIVER_TRACK_TYPES:
        return False
    tokens = _tokenize(_string(track.get("name"))) | _tokenize(_string(track.get("parent_folder_name")))
    return bool(tokens & EFFECT_RETURN_TOKENS)


def _target(track: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": _string(track.get("name")),
        "type": _string(track.get("type")),
        "format": _string(track.get("format")),
        "channel_count": int(track.get("channel_count") or 0),
        "parent_folder_name": _string(track.get("parent_folder_name")) or None,
        "main_output_signalpath_id": _string(track.get("main_output_signalpath_id")) or None,
        "ui_main_input": _string(track.get("ui_main_input")),
        "ui_main_output": _string(track.get("ui_main_output")) or _string(track.get("ui_main_output_raw")),
    }


def _receiver(
    track: Mapping[str, Any],
    tracks: Sequence[Mapping[str, Any]],
    *,
    global_music_route: tuple[str | None, str | None, str | None],
    folder_child_anchors: Mapping[str, str],
) -> dict[str, Any]:
    receiver = _target(track)
    route_signalpath_id, source = _receiver_route_signalpath(track, tracks, global_music_route=global_music_route)
    if not route_signalpath_id and source == "unresolved_receiver_input":
        ui_input = _string(track.get("ui_main_input"))
        if ui_input and ui_input.lower() != "no input":
            source = "ui_named_output_bus"
    receiver["route_signalpath_id"] = route_signalpath_id
    receiver["route_signalpath_source"] = source
    receiver["route_reference_track_name"] = _route_reference_name(track, source, global_music_route)
    if source == "child_main_receiver_output":
        receiver["route_input_bus_name"] = _child_main_receiver_input_bus(_string(track.get("name")), tracks)
    if _string(track.get("type")) == "TType_Aux" and _string(track.get("parent_folder_name")):
        target_folder_name = _string(track.get("parent_folder_name")) or None
        create_after_track_name = _string(track.get("name")) or target_folder_name
        folder_child_anchor_available = True
    else:
        target_folder_name = _string(track.get("name")) or None
        create_after_track_name = folder_child_anchors.get(target_folder_name or "") or target_folder_name
        folder_child_anchor_available = bool(folder_child_anchors.get(target_folder_name or ""))
    receiver["target_folder_name"] = target_folder_name
    receiver["target_folder_action"] = "use_existing_folder"
    receiver["create_after_track_name"] = create_after_track_name
    receiver["folder_child_anchor_available"] = folder_child_anchor_available
    return receiver


def _child_main_receiver_input_bus(parent_name: str, tracks: Sequence[Mapping[str, Any]]) -> str | None:
    if not parent_name:
        return None
    for child in tracks:
        if (
            _string(child.get("parent_folder_name")) == parent_name
            and _string(child.get("type")) in RECEIVER_TRACK_TYPES
            and _is_main_like_receiver_name(_string(child.get("name")))
            and _string(child.get("ui_main_input"))
            and _string(child.get("ui_main_input")).lower() != "no input"
        ):
            return _string(child.get("ui_main_input"))
    return None


def _route_reference_name(
    track: Mapping[str, Any],
    source: str | None,
    global_music_route: tuple[str | None, str | None, str | None],
) -> str | None:
    _signalpath_id, global_source, global_reference = global_music_route
    if source and global_source and source == global_source and global_reference:
        return global_reference
    if source == "ui_named_output_bus":
        ui_input = _string(track.get("ui_main_input"))
        if ui_input and ui_input.lower() != "no input":
            return ui_input
    return _string(track.get("name")) or None


def _receiver_route_signalpath(
    receiver: Mapping[str, Any],
    tracks: Sequence[Mapping[str, Any]],
    *,
    global_music_route: tuple[str | None, str | None, str | None],
) -> tuple[str | None, str | None]:
    """Infer the bus/path that should feed a receiver track.

    A routing folder's own main output points upward to its parent. Newly
    imported audio should normally feed the folder's child Main/Amb aux path
    instead. Existing child audio outputs are the strongest evidence; otherwise
    a child Main/Amb aux output is the best available PTSL-visible proxy.
    """
    receiver_name = _string(receiver.get("name"))
    receiver_type = _string(receiver.get("type"))
    if not receiver_name:
        return None, None

    children = [track for track in tracks if _string(track.get("parent_folder_name")) == receiver_name]
    child_audio_paths = [
        _string(track.get("main_output_signalpath_id"))
        for track in children
        if _string(track.get("type")) in AUDIO_TRACK_TYPES and _string(track.get("main_output_signalpath_id"))
    ]
    if child_audio_paths:
        return Counter(child_audio_paths).most_common(1)[0][0], "child_audio_outputs"

    child_receiver_paths = [
        _string(track.get("main_output_signalpath_id"))
        for track in children
        if _string(track.get("type")) in RECEIVER_TRACK_TYPES
        and _is_main_like_receiver_name(_string(track.get("name")))
        and _string(track.get("main_output_signalpath_id"))
    ]
    if child_receiver_paths:
        return child_receiver_paths[0], "child_main_receiver_output"

    sibling_audio_paths = _sibling_audio_receiver_paths(receiver, tracks)
    if sibling_audio_paths:
        return Counter(sibling_audio_paths).most_common(1)[0][0], "sibling_audio_outputs"

    global_signalpath_id, global_source, _ = global_music_route
    if global_signalpath_id and _can_use_global_music_route(receiver, tracks):
        return global_signalpath_id, global_source

    return None, "unresolved_receiver_input"


def _sibling_audio_receiver_paths(receiver: Mapping[str, Any], tracks: Sequence[Mapping[str, Any]]) -> list[str]:
    if _string(receiver.get("type")) != "TType_Aux" or _looks_effect_return_track(receiver):
        return []
    parent = _string(receiver.get("parent_folder_name"))
    receiver_name = _string(receiver.get("name"))
    if not parent or not receiver_name:
        return []
    sibling_audio = [
        track
        for track in tracks
        if _string(track.get("parent_folder_name")) == parent
        and _string(track.get("type")) in AUDIO_TRACK_TYPES
        and _string(track.get("main_output_signalpath_id"))
    ]
    if _is_main_like_receiver_name(receiver_name):
        return [_string(track.get("main_output_signalpath_id")) for track in sibling_audio]
    return [
        _string(track.get("main_output_signalpath_id"))
        for track in sibling_audio
        if _sibling_name_matches_receiver(receiver_name, _string(track.get("name")))
    ]


def _sibling_name_matches_receiver(receiver_name: str, sibling_name: str) -> bool:
    receiver_tokens = _receiver_match_tokens(receiver_name)
    sibling_tokens = _receiver_match_tokens(sibling_name)
    if receiver_tokens & sibling_tokens:
        return True
    receiver_compact = _compact_receiver_name(receiver_name)
    sibling_compact = _compact_receiver_name(sibling_name)
    if not receiver_compact or not sibling_compact:
        return False
    return any(fragment in receiver_compact and fragment in sibling_compact for fragment in ("kk", "sn", "ryth", "rhythm"))


def _receiver_match_tokens(name: str) -> set[str]:
    ignored = {"aux", "bus", "main", "amb", "l", "r", "left", "right", "top", "bottom", "in", "out"}
    return {token for token in _tokenize(name) if token not in ignored}


def _compact_receiver_name(name: str) -> str:
    compact = re.sub(r"[^a-z0-9]+", "", name.lower())
    for suffix in ("bus", "aux", "left", "right"):
        if compact.endswith(suffix):
            compact = compact[: -len(suffix)]
    return compact


def _is_available_audio_target(track: Mapping[str, Any]) -> bool:
    return (
        _string(track.get("type")) in AUDIO_TRACK_TYPES
        and not bool(track.get("contains_clips"))
        and not _string(track.get("name")).startswith("MP_")
    )


def _target_channel_compatible(audio_file: ClassifiedAudioFile, target: Mapping[str, Any]) -> bool:
    if audio_file.channel_count is None:
        return True
    target_channels = int(target.get("channel_count") or 0)
    if audio_file.channel_count == 1 and target_channels == 2 and _stereo_pair_side(audio_file) is not None:
        return True
    if _orchestral_part_aliases(_semantic_source_tokens(audio_file.path.stem)) & _orchestral_part_aliases(_track_haystack(target)):
        return True
    if _normalize_role(audio_file.detected_role) == "rise_hit" and _track_has_rise_hit_name(target):
        return True
    return target_channels in {0, audio_file.channel_count}


def _target_is_forbidden_for_source(audio_file: ClassifiedAudioFile, target: Mapping[str, Any]) -> bool:
    source_tokens = _semantic_source_tokens(audio_file.path.stem)
    target_name = _normalize_role(_string(target.get("name")))
    role = _normalize_role(audio_file.detected_role)
    if source_tokens & {"cymbal", "cymbals", "cym"} and target_name in {"oh", "room", "kk_in", "kk_out", "kk_bus", "sn_top", "sn_bottom", "sn_bus"}:
        return True
    if role == "drums" and source_tokens & {"loop"} and target_name in {"oh", "room", "kk_in", "kk_out", "kk_bus", "sn_top", "sn_bottom", "sn_bus"}:
        return True
    if source_tokens & {"hh", "hat", "hihat", "hi_hat"} and target_name in {"t1", "t2", "t3", "tom", "toms", "ftom", "floor_tom"}:
        return True
    if source_tokens & {"ftom", "floor", "floor_tom"} and target_name in {"hh", "hat", "hihat", "hi_hat"}:
        return True
    if role == "percussion" and (
        not _track_looks_percussion_target(target)
        or _normalize_role(_string(target.get("parent_folder_name"))) == "drum"
        or target_name in {"oh", "room", "kk_in", "kk_out", "kk_bus", "sn_top", "sn_bottom", "sn_bus"}
    ):
        return True
    parent_name = _normalize_role(_string(target.get("parent_folder_name")))
    unknown_folder = _source_named_folder_for_unknown(audio_file)
    if role in {"unknown", "other"} and not (
        target_name == "other"
        or parent_name == "other"
        or (unknown_folder and target_name == _normalize_role(unknown_folder))
        or (unknown_folder and parent_name == _normalize_role(unknown_folder))
    ):
        return True
    if role == "synth_fx" and not _track_has_any_token(target, {"fx", "sfx"}):
        return True
    if role == "rise_hit" and not (_track_has_any_token(target, {"fx", "sfx"}) or _track_has_rise_hit_name(target)):
        return True
    if role == "backing_vocal" and (target_name.startswith("lv") or parent_name.startswith("lv")):
        return True
    if role == "lead_vocal" and (
        target_name.startswith("bv")
        or parent_name.startswith("bv")
        or target_name.startswith("bgv")
        or parent_name.startswith("bgv")
    ):
        return True
    if role in {"strings", "woodwinds", "brass", "percussion"}:
        source_part = _orchestral_part_aliases(_semantic_source_tokens(audio_file.path.stem))
        target_part = _orchestral_part_aliases(_track_haystack(target))
        if source_part and target_part and not (source_part & target_part):
            return True
    if role == "strings":
        parent = _string(target.get("parent_folder_name"))
        preferred = _string_pass_folder_name(audio_file.path.stem)
        if parent in {"First", "Double", "Trible"} and parent != preferred:
            return True
    return False


def _receiver_is_forbidden_for_source(audio_file: ClassifiedAudioFile, receiver: Mapping[str, Any]) -> bool:
    source_tokens = _semantic_source_tokens(audio_file.path.stem)
    receiver_name = _normalize_role(_string(receiver.get("name")))
    folder_name = _normalize_role(_string(receiver.get("target_folder_name")) or _string(receiver.get("parent_folder_name")))
    role = _normalize_role(audio_file.detected_role)
    unknown_folder = _source_named_folder_for_unknown(audio_file)
    if role in {"unknown", "other"} and not (
        receiver_name == "other"
        or folder_name == "other"
        or (unknown_folder and receiver_name == _normalize_role(unknown_folder))
        or (unknown_folder and folder_name == _normalize_role(unknown_folder))
    ):
        return True
    if role == "backing_vocal" and (receiver_name.startswith("lv") or folder_name.startswith("lv")):
        return True
    if role == "lead_vocal" and (
        receiver_name.startswith(("bv", "bgv")) or folder_name.startswith(("bv", "bgv"))
    ):
        return True
    if role == "synth_fx" and not _track_has_any_token(receiver, {"fx", "sfx"}):
        return True
    if role == "rise_hit" and not (_track_has_any_token(receiver, {"fx", "sfx"}) or _track_has_rise_hit_name(receiver)):
        return True
    if source_tokens & {"cymbal", "cymbals", "cym"} and receiver_name in {"oh", "room", "kk_bus", "sn_bus"}:
        return True
    if role == "drums" and source_tokens & {"loop"} and receiver_name in {"oh", "room", "kk_bus", "sn_bus"}:
        return True
    if source_tokens & {"hh", "hat", "hihat", "hi_hat"} and receiver_name in {"t1", "t2", "t3", "tom", "toms", "ftom", "floor_tom"}:
        return True
    if source_tokens & {"ftom", "floor", "floor_tom"} and receiver_name in {"hh", "hat", "hihat", "hi_hat"}:
        return True
    if role == "percussion" and (
        not _track_looks_percussion_target(receiver)
        or receiver_name in {"oh", "room", "kk_bus", "sn_bus", "drum"}
    ):
        return True
    return False


def _track_looks_percussion_target(track: Mapping[str, Any]) -> bool:
    return bool(_track_haystack(track) & {"perc", "prec", "percussion", "timp", "timpani", "sn_orch"})


def _track_has_any_token(track: Mapping[str, Any], tokens: set[str]) -> bool:
    return bool(_track_haystack(track) & tokens)


def _track_has_rise_hit_name(track: Mapping[str, Any]) -> bool:
    haystack = _track_haystack(track)
    return bool(haystack & {"r_h", "rise_hit", "risehit"}) or ("rise" in haystack and "hit" in haystack) or {"r", "h"} <= haystack


def _can_use_receiver_main_output(receiver_name: str) -> bool:
    tokens = _tokenize(receiver_name)
    normalized = _normalize_role(receiver_name)
    if normalized in {"piano", "keys", "harpsichord", "other"}:
        return False
    section_tokens = {
        "strings",
        "string",
        "st",
        "ww",
        "woodwind",
        "woodwinds",
        "brass",
        "bs",
        "prec",
        "perc",
        "percussion",
        "drum",
        "drums",
        "first",
        "frist",
        "double",
        "trible",
        "triple",
    }
    return bool(tokens & section_tokens)


def _is_receiver_candidate(track: Mapping[str, Any]) -> bool:
    return _string(track.get("type")) in (RECEIVER_TRACK_TYPES | ORGANIZATION_TRACK_TYPES) and bool(_string(track.get("name")))


def _is_main_like_receiver_name(name: str) -> bool:
    tokens = _tokenize(name)
    return bool(tokens & {"main", "amb", "ambient", "stem", "bed"})


def _can_use_global_music_route(receiver: Mapping[str, Any], tracks: Sequence[Mapping[str, Any]]) -> bool:
    name = _string(receiver.get("name"))
    if not name:
        return False
    if _looks_vocal(name):
        return False
    receiver_type = _string(receiver.get("type"))
    if receiver_type in ORGANIZATION_TRACK_TYPES:
        return True
    children = [track for track in tracks if _string(track.get("parent_folder_name")) == name]
    return not children


def _global_music_route_signalpath(tracks: Sequence[Mapping[str, Any]]) -> tuple[str | None, str | None, str | None]:
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for track in tracks:
        signalpath_id = _string(track.get("main_output_signalpath_id"))
        if signalpath_id:
            groups.setdefault(signalpath_id, []).append(track)
    if not groups:
        return None, None, None

    has_ins = any(_normalize_role(_string(track.get("name"))) == "ins" for track in tracks)
    scored: list[tuple[int, str, str, str]] = []
    for signalpath_id, members in groups.items():
        names = [_string(track.get("name")) for track in members]
        types = {_string(track.get("type")) for track in members}
        ui_outputs = [_string(track.get("ui_main_output")) or _string(track.get("ui_main_output_raw")) for track in members]
        if "TType_Master" in types:
            continue
        audio_count = sum(1 for track in members if _string(track.get("type")) in AUDIO_TRACK_TYPES)
        receiver_count = sum(1 for track in members if _string(track.get("type")) in RECEIVER_TRACK_TYPES)

        bed_hits = sum(1 for output in ui_outputs if "bed" in output.lower())
        if bed_hits:
            scored.append((100 + bed_hits * 4 + audio_count + receiver_count, signalpath_id, "global_atmos_bed", "Bed 1-10"))
            continue

        score = audio_count * 4 + receiver_count
        instrumental_score = sum(3 for name in names if _looks_instrumental(name))
        score += instrumental_score
        score -= sum(8 for name in names if _looks_vocal(name))
        score -= sum(12 for name in names if _looks_master_or_print(name))
        if has_ins and score > 0:
            scored.append((score, signalpath_id, "global_instrumental_stem", "INS"))
            continue

        receiver_names = [
            name
            for name, track in zip(names, members)
            if _string(track.get("type")) in RECEIVER_TRACK_TYPES and _looks_instrumental(name)
        ]
        if not has_ins and receiver_count >= 2 and len(receiver_names) >= 2 and instrumental_score > 0:
            scored.append((score, signalpath_id, "global_classical_music_stem", "Mastering"))

    if not scored:
        return None, None, None
    _, signalpath_id, source, reference = max(scored, key=lambda item: (item[0], item[1]))
    return signalpath_id, source, reference


def _usable_receiver_match(receiver: Mapping[str, Any] | None) -> bool:
    if receiver is None:
        return False
    if not _string(receiver.get("route_signalpath_id")) and _string(receiver.get("route_signalpath_source")) not in {
        "ui_main_aux_input_bus",
        "ui_named_output_bus",
    }:
        return False
    score = int(receiver.get("score") or 0)
    return score >= 5 and _has_semantic_match(receiver)


def _global_fallback_receiver(
    audio_file: ClassifiedAudioFile,
    global_music_route: tuple[str | None, str | None, str | None],
    *,
    folder_names: set[str],
    folder_child_anchors: Mapping[str, str],
    preferred_folder: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    signalpath_id, source, reference_name = global_music_route
    if not signalpath_id or not source:
        return None
    if _looks_vocal(audio_file.path.stem) or _looks_vocal(audio_file.detected_role) or _looks_vocal(audio_file.target_track):
        return None
    folder_name = _target_folder_name_for_audio(audio_file, preferred_folder)
    folder_child_anchor = folder_child_anchors.get(folder_name)
    folder_action = "use_existing_folder" if folder_name in folder_names else "create_basic_folder"
    if folder_action == "create_basic_folder":
        folder_action = "create_routing_folder"
    route_reference_name = folder_name if folder_action == "create_routing_folder" else (reference_name or "INS")
    return {
        "name": route_reference_name,
        "type": "global_fallback",
        "format": "TFormat_Stereo",
        "channel_count": audio_file.channel_count or 0,
        "parent_folder_name": None,
        "target_folder_name": folder_name,
        "target_folder_action": folder_action,
        "create_after_track_name": folder_child_anchor or folder_name,
        "folder_child_anchor_available": bool(folder_child_anchor),
        "main_output_signalpath_id": None,
        "route_signalpath_id": signalpath_id,
        "route_signalpath_source": source,
        "route_reference_track_name": route_reference_name,
        "score": 6,
        "reasons": ("global_music_fallback",),
    }


def _folder_names(tracks: Sequence[Mapping[str, Any]]) -> set[str]:
    names: set[str] = set()
    for track in tracks:
        if _string(track.get("type")) in (ORGANIZATION_TRACK_TYPES | RECEIVER_TRACK_TYPES):
            name = _string(track.get("name"))
            if name:
                names.add(name)
    return names


def _folder_child_anchors(tracks: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    anchors: dict[str, tuple[int, str]] = {}
    for fallback_index, track in enumerate(tracks):
        parent_name = _string(track.get("parent_folder_name"))
        child_name = _string(track.get("name"))
        if not parent_name or not child_name:
            continue
        raw_index = track.get("index")
        order = raw_index if isinstance(raw_index, int) else fallback_index
        current = anchors.get(parent_name)
        if current is None or order >= current[0]:
            anchors[parent_name] = (order, child_name)
    return {name: child_name for name, (_order, child_name) in anchors.items()}


def _target_folder_name_for_audio(audio_file: ClassifiedAudioFile, preferred_folder: Mapping[str, Any] | None) -> str:
    if _normalize_role(audio_file.detected_role) in {"harpsichord", "main_pair", "solo"}:
        return _default_folder_name_for_audio(audio_file)
    if preferred_folder is not None and _has_semantic_match(preferred_folder):
        name = _string(preferred_folder.get("name"))
        if name and not _looks_bus_only_folder(name) and not _looks_effect_return_track(preferred_folder):
            return name
    return _default_folder_name_for_audio(audio_file)


def _looks_bus_only_folder(name: str) -> bool:
    normalized = _normalize_role(name)
    return normalized in {"ins", "voc", "bus", "master", "print"} or "bed_1_10" in normalized


def _default_folder_name_for_audio(audio_file: ClassifiedAudioFile) -> str:
    role = _normalize_role(audio_file.detected_role)
    target = _normalize_role(audio_file.target_track)
    source_tokens = _tokenize(audio_file.path.stem)
    if role in {"unknown", "other"}:
        source_folder = _source_named_folder_for_unknown(audio_file)
        if source_folder:
            return source_folder
    if role in {"unknown", "other"} and target in {"unknown", "other"}:
        return "Other"
    if role in {"lead_vocal", "backing_vocal", "vocals", "vocal"}:
        return "Vocals"
    if role in {"drums", "drum"}:
        return "Drum"
    if role == "percussion":
        return "Percussion"
    if role in {"bass", "synth_bass"}:
        return "Bass"
    if role in {"acoustic_guitar"} or source_tokens & {"ag", "agt", "agta", "acoustic"}:
        return "AGTA"
    if role in {"electric_guitar", "rhythm_guitar", "lead_guitar"} or source_tokens & {"eg", "egt", "egta", "electric"}:
        return "EGTA"
    if role == "guitar":
        return "Guitar"
    if role in {"piano", "keys", "synth_keys"}:
        return "Piano" if role == "piano" else "Keys"
    if role == "harpsichord":
        return "Harpsichord"
    if role == "main_pair":
        return _main_pair_default_folder_name(audio_file)
    if role == "solo":
        return "Solo"
    if role == "synth_pad":
        return "Pad"
    if role == "rise_hit":
        return "Rise & Hit"
    if role == "synth_fx":
        return "FX"
    if role == "strings":
        return "Strings"
    if role == "woodwinds":
        return "WW"
    if role == "brass":
        return "Brass"
    if role == "chinese_folk":
        return "民乐"
    if role == "world_folk":
        return "World Folk"
    if target not in {"unknown", "other"}:
        return _display_folder_name(target)
    return "Other"


def _main_pair_default_folder_name(audio_file: ClassifiedAudioFile) -> str:
    tokens = _semantic_source_tokens(audio_file.path.stem)
    if tokens & {"strings", "string", "str", "st"}:
        return "Strings"
    if tokens & {"ww", "woodwind", "woodwinds", "fl", "flute", "ob", "oboe", "cl", "clarinet", "fg", "bn", "bassoon"}:
        return "WW"
    if tokens & {"brass", "bs", "horn", "fh", "trumpet", "tpt", "tp", "trombone", "tbn", "tb", "tuba"}:
        return "Brass"
    if tokens & {"perc", "prec", "percussion", "timp", "timpani"}:
        return "Percussion"
    if tokens & {"piano", "keys"}:
        return "Piano"
    if tokens & {"vocal", "vocals", "vox", "voc"}:
        return "Vocals"
    return "Main"


def _source_named_folder_for_unknown(audio_file: ClassifiedAudioFile) -> str | None:
    tokens = _semantic_source_tokens(audio_file.path.stem)
    if tokens & {"dizi", "xiao", "shakuhachi", "flute", "bamboo"}:
        return "民乐"
    return None


def _display_folder_name(value: str) -> str:
    special = {"ww": "WW", "fx": "FX", "agta": "AGTA", "egta": "EGTA"}
    if value in special:
        return special[value]
    return " ".join(part.upper() if len(part) <= 2 else part.capitalize() for part in value.split("_") if part) or "Other"


def _looks_instrumental(name: str) -> bool:
    tokens = _tokenize(name)
    return bool(
        tokens
        & {
            "ins",
            "inst",
            "instrumental",
            "drum",
            "bass",
            "piano",
            "harpsichord",
            "guitar",
            "agta",
            "egta",
            "strings",
            "ww",
            "brass",
            "prec",
            "pad",
            "fx",
            "ab",
            "solo",
            "harpsichord",
            "rise",
            "hit",
            "impact",
            "riser",
            "other",
            "orch",
            "bed",
            "dizi",
            "xiao",
            "fl",
        }
    )


def _looks_vocal(name: str) -> bool:
    tokens = _tokenize(name)
    return bool(tokens & {"voc", "vocal", "vocals", "vox", "lv", "bv"})


def _looks_master_or_print(name: str) -> bool:
    tokens = _tokenize(name)
    return bool(tokens & {"master", "mastering", "print", "mix"})


def _index_warnings(template_index: Mapping[str, Any], tracks: Sequence[Mapping[str, Any]]) -> list[str]:
    warnings: list[str] = []
    ui_merge = template_index.get("ui_merge")
    if isinstance(ui_merge, Mapping) and not bool(ui_merge.get("ui_coverage_complete")):
        warnings.append("ui_coverage_incomplete")
    no_output = [
        _string(track.get("name"))
        for track in tracks
        if _string(track.get("type")) in AUDIO_TRACK_TYPES
        and not _string(track.get("main_output_signalpath_id"))
        and _string(track.get("ui_main_output")).lower() == "no output"
    ]
    if no_output:
        warnings.append(f"audio_targets_with_no_output:{','.join(sorted(no_output))}")
    return warnings


def _track_haystack(track: Mapping[str, Any]) -> set[str]:
    raw_names = {
        _normalize_role(_string(track.get("name"))),
        _normalize_role(_string(track.get("parent_folder_name"))),
    }
    return raw_names | set().union(
        _tokenize(_string(track.get("name"))),
        _tokenize(_string(track.get("parent_folder_name"))),
        _tokenize(_string(track.get("format"))),
    )


def _role_tokens(role: str) -> set[str]:
    if role == "main_pair":
        return {"ab", "main_pair", "pair"}
    return _tokenize(role)


def _role_aliases(role: str) -> set[str]:
    tokens = _tokenize(role)
    aliases = _aliases_for_tokens(tokens)
    aliases |= set(tokens)
    return aliases


def _aliases_for_tokens(tokens: set[str]) -> set[str]:
    aliases: set[str] = set(tokens)
    if tokens & {"drum", "drums"}:
        aliases |= {"drum", "drums", "kk", "kick", "sn", "snare", "t1", "t2", "t3", "hh", "ride", "oh", "room"}
    if tokens & {"kick", "kk"}:
        aliases |= {"kk", "kick"}
    if tokens & {"snare", "sn"}:
        aliases |= {"sn", "snare"}
    if tokens & {"overhead", "overheads", "oh"}:
        aliases |= {"oh", "overhead", "overheads"}
    if tokens & {"cymbal", "cymbals", "cym"}:
        aliases |= {"oh", "hh", "cymbal", "cymbals"}
    if tokens & {"hh", "hat", "hihat", "hi_hat"}:
        aliases |= {"hh", "hat", "hihat", "hi_hat"}
    if tokens & {"tom", "toms"}:
        aliases |= {"t1", "t2", "t3", "tom", "toms"}
    if tokens & {"ftom", "floor", "floor_tom"}:
        aliases |= {"t3", "tom", "toms", "ftom", "floor", "floor_tom"}
    if tokens & {"vocal", "vocals", "vox", "lead"}:
        aliases |= {"lv", "lead", "vocal", "vocals", "vox"}
    if tokens & {"voc"}:
        aliases |= {"lv", "vocal", "vocals", "vox"}
    if tokens & {"backing", "bv", "background"}:
        aliases |= {"bv", "backing", "vocal", "vocals"}
    if tokens & {"bass"}:
        aliases |= {"bass"}
    if tokens & {"guitar", "guitars", "acoustic"}:
        aliases |= {"guitar", "gta", "agta", "acoustic"}
    if tokens & {"electric", "rhythm"}:
        aliases |= {"egta", "ryth", "rythgta", "rhythm", "electric"}
    if {"a", "g"}.issubset(tokens) or tokens & {"ag", "agt"}:
        aliases |= {"agta", "guitar", "acoustic"}
    if {"e", "g"}.issubset(tokens) or tokens & {"eg", "egt"}:
        aliases |= {"egta", "guitar", "electric"}
    if tokens & {"string", "strings", "str", "st"}:
        aliases |= {"strings", "main", "amb"}
    aliases |= _orchestral_part_aliases(tokens)
    if tokens & {"piano", "keys"}:
        aliases |= {"piano", "keys"}
    if tokens & {"harpsichord", "cembalo", "clavecin"}:
        aliases |= {"harpsichord", "piano", "keys"}
    if tokens & {"ab", "ortf", "decca", "xy", "ms", "midside", "blumlein", "nos", "din", "foa", "hoa", "ambi", "ambisonic", "ambisonics"}:
        aliases |= {"ab", "ortf", "decca", "xy", "ms", "midside", "main", "pair", "tree", "array", "room", "surround", "immersive", "ambi", "ambisonic", "ambisonics"}
    if tokens & {"solo"}:
        aliases |= {"solo"}
    if tokens & {"pad", "synth"}:
        aliases |= {"pad", "synth"}
    if tokens & {"rise", "riser", "risers", "hit", "hits", "impact", "impacts", "boom", "braam", "whoosh", "woosh", "sweep", "downlifter", "uplifter", "transition"}:
        aliases |= {"rise", "riser", "hit", "hits", "impact", "impacts", "fx", "sfx", "r_h", "rh", "rise_hit", "risehit"}
    if tokens & {"brass", "bs", "horn", "fh", "frenchhorn", "cor", "trumpet", "tpt", "tp", "trombone", "tbn", "tb", "tuba", "euph", "euphonium"}:
        aliases |= {"brass", "bs", "horn", "fh", "cor", "tp", "tpt", "trumpet", "tb", "tbn", "trombone", "tuba", "euph", "euphonium"}
    if tokens & {"woodwind", "woodwinds", "ww", "fl", "flute", "picc", "piccolo", "ob", "oboe", "cl", "clarinet", "bcl", "bassclarinet", "fg", "bn", "bassoon", "sax", "saxophone"}:
        aliases |= {"ww", "woodwind", "woodwinds", "fl", "flute", "picc", "piccolo", "ob", "oboe", "cl", "clarinet", "bcl", "bassclarinet", "fg", "bn", "bassoon", "sax", "saxophone"}
    pass_number = _orchestral_pass_alias(tokens)
    if pass_number == "frist":
        aliases |= {"frist", "first"}
    elif pass_number == "double":
        aliases |= {"double"}
    elif pass_number == "trible":
        aliases |= {"trible", "triple"}
    if tokens & {"percussion", "perc", "prec", "timp", "timpani", "gran", "cassa", "bassdrum", "snare", "cymbal", "cymbals", "tam", "gong", "triangle", "tambourine", "shaker", "marimba", "xylophone", "glock", "vibes", "loop"}:
        aliases |= {"prec", "perc", "percussion", "timp", "timpani", "gran", "cassa", "bassdrum", "snare", "cymbal", "cymbals", "tam", "gong", "triangle", "tambourine", "shaker", "marimba", "xylophone", "glock", "vibes"}
    if tokens & {"dizi", "xiao", "shakuhachi", "flute", "bamboo"}:
        aliases |= {"民乐", "folk", "ethnic", "dizi", "xiao", "shakuhachi"}
    return aliases


def _orchestral_part_aliases(tokens: set[str]) -> set[str]:
    aliases: set[str] = set()
    if tokens & {"vi2", "vln2", "vn2"} or (tokens & {"vln", "violin", "vn"} and tokens & {"ii", "2"}):
        aliases |= {"v2", "vi2", "vln2", "vn2"}
    elif tokens & {"vi", "vi1", "vln1", "vn1"} or (tokens & {"vln", "violin", "vn"} and tokens & {"i", "1"}):
        aliases |= {"v1", "vi", "vi1", "vln1", "vn1"}
    if tokens & {"vla", "va", "viola"}:
        aliases |= {"va", "vla", "viola"}
    if tokens & {"vc", "cello", "violoncello"}:
        aliases |= {"vc", "cello", "violoncello"}
    if tokens & {"cb", "db", "doublebass", "contrabass"} or {"double", "bass"}.issubset(tokens):
        aliases |= {"db", "cb", "doublebass", "contrabass"}
    if tokens & {"fl", "flute"}:
        aliases |= {"fl", "flute"}
    if tokens & {"picc", "piccolo"}:
        aliases |= {"picc", "piccolo"}
    if tokens & {"ob", "oboe"}:
        aliases |= {"ob", "oboe"}
    if tokens & {"cl", "clarinet"}:
        aliases |= {"cl", "clarinet"}
    if tokens & {"bcl", "bassclarinet"}:
        aliases |= {"bcl", "bassclarinet"}
    if tokens & {"fg", "bn", "bassoon"}:
        aliases |= {"fg", "bn", "bassoon"}
    if tokens & {"sax", "saxophone"}:
        aliases |= {"sax", "saxophone"}
    if tokens & {"horn", "fh", "frenchhorn", "cor"}:
        aliases |= {"horn", "fh", "cor", "frenchhorn"}
    if tokens & {"tp", "tpt", "trumpet"}:
        aliases |= {"tp", "tpt", "trumpet"}
    if tokens & {"tb", "tbn", "trombone"}:
        aliases |= {"tb", "tbn", "trombone"}
    if tokens & {"tuba"}:
        aliases |= {"tuba"}
    if tokens & {"timp", "timpani"}:
        aliases |= {"timp", "timpani"}
    return aliases


def _orchestral_pass_alias(tokens: set[str]) -> str | None:
    if tokens & {"frist", "first"}:
        return "frist"
    if tokens & {"double", "dbl"}:
        return "double"
    if tokens & {"trible", "triple", "tri"}:
        return "trible"
    for token in tokens:
        lower = token.lower()
        if lower.startswith(("dup", "dub", "duplicate")):
            digits = "".join(ch for ch in lower if ch.isdigit())
            if digits in {"1", "01"}:
                return "double"
            if digits in {"2", "02"}:
                return "trible"
    duplicate_tokens = {"dup", "dub", "duplicate"}
    if tokens & duplicate_tokens:
        if tokens & {"2", "02"}:
            return "trible"
        if tokens & {"1", "01"}:
            return "double"
    return None


def _explicit_pass_aliases(tokens: set[str]) -> set[str]:
    pass_alias = _orchestral_pass_alias(tokens)
    if pass_alias == "frist":
        return {"frist", "first"}
    if pass_alias == "double":
        return {"double"}
    if pass_alias == "trible":
        return {"trible", "triple"}
    return set()


def _specificity(track: Mapping[str, Any]) -> int:
    name = _string(track.get("name"))
    return -len(name), -int(track.get("channel_count") or 0)


def _has_semantic_match(track: Mapping[str, Any]) -> bool:
    pass_only_aliases = {"source_alias:frist", "source_alias:first", "source_alias:double", "source_alias:trible", "source_alias:triple"}
    return any(
        str(reason).startswith(
            (
                "role_token:",
                "source_token:",
                "source_alias:",
                "role_alias:",
                "parent_folder_role_match",
                "main_pair_format",
                "preferred_role_receiver:",
                "section_pair_main_receiver",
                "rise_hit_track_match",
            )
        )
        and str(reason) not in pass_only_aliases
        for reason in track.get("reasons", ())
    )


def _semantic_source_tokens(value: str) -> set[str]:
    return {
        token
        for token in _tokenize(value)
        if not token.isdigit() and token not in CHANNEL_POSITION_TOKENS and token not in PLAYING_TECHNIQUE_TOKENS
    }


def _confidence(score: int, warnings: Sequence[str]) -> str:
    if warnings:
        return "review"
    if score >= 10:
        return "high"
    if score >= 5:
        return "medium"
    return "low"


def _format_for_audio(audio_file: ClassifiedAudioFile) -> str:
    if audio_file.channel_count == 1:
        return "TFormat_Mono"
    if audio_file.channel_count == 2:
        return "TFormat_Stereo"
    return "TFormat_Mono"


SHORT_TRACK_NAME_BYTES = 11


def _import_track_name(audio_file: ClassifiedAudioFile, used_names: set[str]) -> str:
    stem = re.sub(r"[\s.]+", "_", audio_file.path.stem.strip())
    stem = re.sub(r"_+", "_", stem).strip("_")
    compact = _short_track_name(stem or "Audio", audio_file)
    unique = _unique_short_name(compact, used_names)
    used_names.add(unique)
    return unique


def _short_track_name(stem: str, audio_file: ClassifiedAudioFile) -> str:
    safe_stem = re.sub(r"[\s.]+", "_", stem.strip())
    safe_stem = re.sub(r"_+", "_", safe_stem).strip("_")
    if safe_stem and re.fullmatch(r"[A-Za-z0-9_]+", safe_stem) and len(safe_stem.encode("utf-8")) <= SHORT_TRACK_NAME_BYTES:
        return safe_stem

    normalized = re.sub(r"[^A-Za-z0-9]+", "", stem)
    if normalized and len(normalized.encode("utf-8")) <= SHORT_TRACK_NAME_BYTES:
        return normalized

    tokens = _ordered_tokens(stem)
    lower_tokens = [token.lower() for token in tokens]
    channel = ""
    if lower_tokens and lower_tokens[-1] in {"ll", "lc", "l", "c", "r", "rc", "rr"}:
        channel = tokens[-1].upper()
        tokens = tokens[:-1]
        lower_tokens = lower_tokens[:-1]
    number = "".join(token for token in tokens if token.isdigit())[-4:]
    role = _normalize_role(audio_file.detected_role)
    detail = _normalize_role(audio_file.detected_detail or "")
    prefix = _short_prefix_for_audio(role, detail, lower_tokens)
    if role == "main_pair":
        prefix = _main_pair_prefix(lower_tokens) or prefix
    body = "".join(_short_token(token) for token in tokens if not token.isdigit())
    body = re.sub(r"[^A-Za-z0-9]+", "", body)
    prefix_body = body if body.lower().startswith(prefix.lower()) else f"{prefix}{body}"
    if role == "solo":
        candidates = [
            f"{prefix}{number}{channel}",
            f"{prefix_body}{number}{channel}",
            f"{body}{number}{channel}",
            f"{prefix}{channel}",
            "Audio",
        ]
    else:
        candidates = [
            f"{prefix_body}{number}{channel}",
            f"{body}{number}{channel}",
            f"{prefix}{number}{channel}",
            f"{prefix}{channel}",
            "Audio",
        ]
    for candidate in candidates:
        clipped = _clip_to_bytes(candidate, SHORT_TRACK_NAME_BYTES)
        if clipped:
            return clipped
    return "Audio"


def _short_prefix_for_audio(role: str, detail: str, tokens: Sequence[str]) -> str:
    if role == "solo" and detail:
        detail_prefix = {
            "violin": "SoloVn",
            "viola": "SoloVa",
            "cello": "SoloVc",
            "double_bass": "SoloDb",
            "piano": "SoloPf",
            "harpsichord": "SoloHps",
            "flute": "SoloFl",
            "clarinet": "SoloCl",
            "oboe": "SoloOb",
            "bassoon": "SoloFg",
            "trumpet": "SoloTp",
            "trombone": "SoloTb",
            "horn": "SoloHn",
        }.get(detail)
        if detail_prefix:
            return detail_prefix
    role_prefix = {
        "main_pair": "Main",
        "solo": "Solo",
        "harpsichord": "Hps",
        "bass": "Bass",
        "synth_bass": "Sub",
        "piano": "Pno",
        "strings": "Str",
        "woodwinds": "WW",
        "brass": "Brs",
        "percussion": "Perc",
        "chinese_folk": "Folk",
        "rise_hit": "RiseHit",
        "synth_fx": "FX",
        "synth_pad": "Pad",
        "vocals": "Vox",
        "lead_vocal": "LV",
        "backing_vocal": "BV",
    }.get(role)
    if role_prefix:
        return role_prefix
    for token in tokens:
        shortened = _short_token(token)
        if shortened:
            return shortened
    return "Audio"


def _main_pair_prefix(tokens: Sequence[str]) -> str | None:
    aliases = {
        "ab": "AB",
        "ortf": "ORTF",
        "decca": "Decca",
        "tree": "Decca",
        "xy": "XY",
        "ms": "MS",
        "midside": "MS",
        "blumlein": "Blum",
        "nos": "NOS",
        "din": "DIN",
        "foa": "FOA",
        "hoa": "HOA",
        "ambi": "Ambi",
        "ambisonic": "Ambi",
        "ambisonics": "Ambi",
    }
    for token in tokens:
        if token in aliases:
            return aliases[token]
    return None


def _short_token(token: str) -> str:
    aliases = {
        "main": "",
        "pair": "",
        "solo": "",
        "violin": "Vn",
        "viola": "Va",
        "cello": "Vc",
        "doublebass": "Db",
        "bass": "Bass",
        "harpsichord": "Hps",
        "piano": "Pno",
        "strings": "Str",
        "string": "Str",
        "woodwinds": "WW",
        "brass": "Brs",
        "percussion": "Perc",
        "duplicate": "Dup",
        "dup": "Dup",
        "dub": "Dup",
    }
    lowered = token.lower()
    if lowered in aliases:
        return aliases[lowered]
    return token[:4].capitalize()


def _unique_short_name(name: str, used_names: set[str]) -> str:
    if name not in used_names:
        return name
    for index in range(2, 1000):
        suffix = str(index)
        base = _clip_to_bytes(name, SHORT_TRACK_NAME_BYTES - len(suffix))
        candidate = f"{base}{suffix}"
        if candidate not in used_names:
            return candidate
    raise TemplateIndexError("Could not allocate a unique short track name.")


def _clip_to_bytes(value: str, max_bytes: int) -> str:
    kept = ""
    for char in value:
        if len((kept + char).encode("utf-8")) > max_bytes:
            break
        kept += char
    return kept.strip("_")


def _recording_format_aliases(tokens: set[str]) -> set[str]:
    aliases = _aliases_for_tokens(tokens)
    if tokens & {"stlr", "stereo", "lr"}:
        aliases |= {"stlr", "stereo", "lr", "main", "pair"}
    if tokens & {"main", "pair", "mic", "mics", "microphone", "microphones"}:
        aliases |= {"main", "pair", "mic", "mics", "mainpair"}
    if tokens & {"surround", "room", "array", "immersive"}:
        aliases |= {"surround", "room", "array", "immersive", "main"}
    return aliases


def _stereo_pair_side(audio_file: ClassifiedAudioFile) -> str | None:
    if audio_file.channel_count != 1:
        return None
    pan = _pan_from_name(audio_file.path.stem)
    if pan == -100:
        return "L"
    if pan == 100:
        return "R"
    return None


def _section_pair_side(audio_file: ClassifiedAudioFile) -> str | None:
    if audio_file.channel_count != 1:
        return None
    compact = re.sub(r"[^a-z0-9]+", "", audio_file.path.stem.lower())
    if re.fullmatch(r"(strings?|str|st|woodwinds?|ww|brass|bs|percussion|perc|prec)[lr]", compact):
        return "L" if compact.endswith("l") else "R"
    tokens = [token.lower() for token in _ordered_tokens(audio_file.path.stem)]
    if len(tokens) == 2 and tokens[1] in {"l", "r"}:
        normalized_first = _normalize_role(tokens[0])
        if normalized_first in {
            "strings",
            "string",
            "str",
            "st",
            "woodwinds",
            "woodwind",
            "ww",
            "brass",
            "bs",
            "percussion",
            "perc",
            "prec",
        }:
            return tokens[1].upper()
    section_names = {
        "strings",
        "string",
        "str",
        "st",
        "woodwinds",
        "woodwind",
        "ww",
        "brass",
        "bs",
        "percussion",
        "perc",
        "prec",
    }
    if len(tokens) >= 3 and tokens[-1] in {"l", "r"} and all(_normalize_role(token) in section_names for token in tokens[:-1]):
        return tokens[-1].upper()
    return None


def _is_instrument_section_name(name: str) -> bool:
    tokens = _tokenize(name)
    return bool(tokens & {"strings", "st", "ww", "woodwinds", "brass", "bs", "prec", "percussion"})


def _normalize_role(value: str) -> str:
    return value.strip().lower().replace(" ", "_").replace("-", "_")


def _tokenize(value: str) -> set[str]:
    tokens: set[str] = set()
    for match in TOKEN_RE.finditer(value.replace("_", " ")):
        raw_token = match.group(0)
        token = raw_token.lower()
        tokens.add(token)
        alpha_raw = "".join(ch for ch in raw_token if ch.isalpha())
        alpha = alpha_raw.lower()
        digits = "".join(ch for ch in raw_token if ch.isdigit())
        if alpha and alpha != token:
            tokens.add(alpha)
        if digits and digits != token:
            tokens.add(digits)
        if len(alpha_raw) > 1 and alpha_raw[-1] in {"L", "R"}:
            tokens.add(alpha_raw[:-1].lower())
            tokens.add(alpha_raw[-1].lower())
    return tokens


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
