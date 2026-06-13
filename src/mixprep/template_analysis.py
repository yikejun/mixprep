"""Generic template analysis built from PTSL and UI template indexes."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import re
from typing import Any, Mapping, Sequence

from mixprep.template_index import TemplateIndexError


RECEIVER_TYPES = {"TType_Aux", "TType_RoutingFolder", "TType_Master"}
CLIP_SLOT_TYPES = {"TType_Audio", "TType_Instrument"}
FOLDER_TYPES = {"TType_BasicFolder", "TType_RoutingFolder"}
STEM_NAME_RE = re.compile(
    r"(^|[_\s.-])(ins|inst|instrumental|music|mx|voc|vocal|vox|dialog|dx|fx|sfx|amb|stem|bus|bed|master)([_\s.-]|\d|$)",
    re.IGNORECASE,
)


def analyze_template_index(template_index: Mapping[str, Any], *, label: str | None = None) -> dict[str, Any]:
    """Analyze a template index without assuming a specific template family."""
    tracks = template_index.get("tracks")
    if not isinstance(tracks, list):
        raise TemplateIndexError("Template index must include a 'tracks' list.")
    normalized_tracks = [track for track in tracks if isinstance(track, Mapping)]
    by_name = {_string(track.get("name")): track for track in normalized_tracks if _string(track.get("name"))}

    signalpaths = _signalpath_groups(normalized_tracks)
    folder_tree = _folder_tree(normalized_tracks)
    ui_merge = template_index.get("ui_merge") if isinstance(template_index.get("ui_merge"), Mapping) else {}
    ui_coverage = _ui_coverage(normalized_tracks, ui_merge)
    role_groups = _role_groups(normalized_tracks)
    candidates = _candidate_groups(normalized_tracks, signalpaths)
    risks = _risks(normalized_tracks, ui_coverage)
    confidence = _confidence(normalized_tracks, signalpaths, ui_coverage, risks)

    return {
        "label": label or _string(template_index.get("label")) or "unknown",
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "analysis_type": "generic_template_graph",
        "assumptions": [
            "PTSL track list is the coverage baseline.",
            "Signal path IDs are preferred over display names when available.",
            "Track names are weak hints only; routing and type facts are stronger signals.",
            "UI fields supplement PTSL and must not silently fill missing coverage.",
        ],
        "summary": {
            "track_count": len(normalized_tracks),
            "by_type": dict(sorted(Counter(_string(track.get("type")) for track in normalized_tracks).items())),
            "by_format": dict(sorted(Counter(_string(track.get("format")) for track in normalized_tracks).items())),
            "signalpath_group_count": len(signalpaths),
            "folder_count": len(folder_tree["folders"]),
            "ui_coverage_complete": ui_coverage["complete"],
            "confidence": confidence,
        },
        "role_groups": role_groups,
        "folder_tree": folder_tree,
        "signalpath_groups": signalpaths,
        "candidates": candidates,
        "ui_coverage": ui_coverage,
        "risks": risks,
        "track_lookup": {
            name: {
                "type": _string(track.get("type")),
                "format": _string(track.get("format")),
                "parent_folder_name": _string(track.get("parent_folder_name")) or None,
                "main_output_signalpath_id": _string(track.get("main_output_signalpath_id")) or None,
                "ui_capture_status": _string(track.get("ui_capture_status")) or None,
                "role": _string(track.get("role")) or _generic_role(track),
            }
            for name, track in sorted(by_name.items())
        },
    }


def _signalpath_groups(tracks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for track in tracks:
        signalpath_id = _string(track.get("main_output_signalpath_id"))
        if signalpath_id:
            grouped[signalpath_id].append(track)

    groups = []
    for signalpath_id, members in sorted(grouped.items()):
        names = [_string(track.get("name")) for track in members if _string(track.get("name"))]
        receiver_candidates = [
            _string(track.get("name"))
            for track in members
            if _string(track.get("type")) in RECEIVER_TYPES and _string(track.get("name"))
        ]
        audio_sources = [
            _string(track.get("name"))
            for track in members
            if _string(track.get("type")) in CLIP_SLOT_TYPES and _string(track.get("name"))
        ]
        output_names = [_string(track.get("main_output")) or _string(track.get("ui_main_output")) for track in members]
        output_name = _most_common([name for name in output_names if name])
        groups.append(
            {
                "signalpath_id": signalpath_id,
                "output_name": output_name,
                "source_track_count": len(names),
                "source_tracks": names,
                "audio_source_count": len(audio_sources),
                "audio_sources": audio_sources,
                "receiver_candidates": receiver_candidates,
                "formats": sorted({fmt for fmt in (_string(track.get("format")) for track in members) if fmt}),
                "candidate_role": _signalpath_role(output_name, receiver_candidates, audio_sources),
            }
        )
    return groups


def _folder_tree(tracks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    children: dict[str, list[str]] = defaultdict(list)
    folders: dict[str, dict[str, Any]] = {}
    root_tracks: list[str] = []
    for track in tracks:
        name = _string(track.get("name"))
        if not name:
            continue
        parent = _string(track.get("parent_folder_name"))
        if parent:
            children[parent].append(name)
        else:
            root_tracks.append(name)
        if _string(track.get("type")) in FOLDER_TYPES:
            folders[name] = {
                "type": _string(track.get("type")),
                "format": _string(track.get("format")),
                "ui_folder_state": _string(track.get("ui_folder_state")) or None,
                "child_count": 0,
                "children": [],
            }
    for folder, items in children.items():
        if folder in folders:
            folders[folder]["children"] = sorted(items)
            folders[folder]["child_count"] = len(items)
    return {"root_tracks": sorted(root_tracks), "folders": dict(sorted(folders.items()))}


def _role_groups(tracks: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for track in tracks:
        name = _string(track.get("name"))
        if not name:
            continue
        groups[_generic_role(track)].append(name)
    return {role: sorted(names) for role, names in sorted(groups.items())}


def _candidate_groups(
    tracks: Sequence[Mapping[str, Any]],
    signalpaths: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    track_by_name = {_string(track.get("name")): track for track in tracks if _string(track.get("name"))}
    receivers = [
        {
            "name": _string(track.get("name")),
            "type": _string(track.get("type")),
            "format": _string(track.get("format")),
            "reason": _receiver_reason(track),
        }
        for track in tracks
        if _string(track.get("type")) in RECEIVER_TYPES
    ]
    stem_buses = []
    for group in signalpaths:
        receiver_names = [name for name in group.get("receiver_candidates", []) if isinstance(name, str)]
        name_hits = [name for name in receiver_names if STEM_NAME_RE.search(name)]
        if name_hits or int(group.get("audio_source_count") or 0) >= 2:
            stem_buses.append(
                {
                    "signalpath_id": group.get("signalpath_id"),
                    "output_name": group.get("output_name"),
                    "receiver_candidates": receiver_names,
                    "audio_source_count": group.get("audio_source_count"),
                    "reason": "name_hint" if name_hits else "multiple_audio_sources_share_output",
                }
            )
    import_targets = [
        {
            "name": name,
            "format": _string(track.get("format")),
            "parent_folder_name": _string(track.get("parent_folder_name")) or None,
            "main_output_signalpath_id": _string(track.get("main_output_signalpath_id")) or None,
        }
        for name, track in sorted(track_by_name.items())
        if _string(track.get("type")) in CLIP_SLOT_TYPES and not bool(track.get("contains_clips"))
    ]
    return {
        "receiver_tracks": sorted(receivers, key=lambda item: item["name"]),
        "stem_bus_candidates": sorted(stem_buses, key=lambda item: _string(item.get("output_name"))),
        "import_target_candidates": import_targets,
    }


def _ui_coverage(tracks: Sequence[Mapping[str, Any]], ui_merge: Mapping[str, Any]) -> dict[str, Any]:
    if ui_merge:
        missing = [name for name in ui_merge.get("missing_ui_tracks", []) if isinstance(name, str)]
        explicit_complete = ui_merge.get("ui_coverage_complete")
        if not missing and explicit_complete is False:
            missing = [
                _string(track.get("name"))
                for track in tracks
                if _string(track.get("name")) and _string(track.get("ui_capture_status")) == "missing_from_ui_capture"
            ]
        closed = [name for name in ui_merge.get("closed_folders", []) if isinstance(name, str)]
        matched = [name for name in ui_merge.get("matched_tracks", []) if isinstance(name, str)]
        if not matched:
            matched = [
                _string(track.get("name"))
                for track in tracks
                if _string(track.get("name")) and _string(track.get("ui_capture_status")) == "matched"
            ]
        if not missing and matched and (explicit_complete is False or len(matched) < len(tracks)):
            matched_set = set(matched)
            missing = [
                _string(track.get("name"))
                for track in tracks
                if _string(track.get("name")) and _string(track.get("name")) not in matched_set
            ]
        return {
            "available": True,
            "complete": bool(explicit_complete) and not missing,
            "matched_track_count": len(matched),
            "missing_track_count": len(missing),
            "missing_tracks": sorted(missing),
            "closed_folders": sorted(closed),
        }
    missing = [_string(track.get("name")) for track in tracks if _string(track.get("name"))]
    return {
        "available": False,
        "complete": False,
        "matched_track_count": 0,
        "missing_track_count": len(missing),
        "missing_tracks": sorted(missing),
        "closed_folders": [],
    }


def _risks(tracks: Sequence[Mapping[str, Any]], ui_coverage: Mapping[str, Any]) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    missing_outputs = [
        _string(track.get("name"))
        for track in tracks
        if _string(track.get("type")) in RECEIVER_TYPES | CLIP_SLOT_TYPES
        and not _string(track.get("main_output_signalpath_id"))
    ]
    if missing_outputs:
        risks.append(
            {
                "severity": "medium",
                "code": "missing_output_signalpath",
                "message": "Some output-capable tracks do not have a captured main output signalpath id.",
                "tracks": sorted(missing_outputs),
            }
        )
    if not ui_coverage["available"]:
        risks.append(
            {
                "severity": "medium",
                "code": "ui_not_captured",
                "message": "UI-only fields such as inputs and Atmos object assignments are unavailable.",
                "tracks": [],
            }
        )
    elif not ui_coverage["complete"]:
        risks.append(
            {
                "severity": "high",
                "code": "ui_coverage_incomplete",
                "message": "PTSL tracks exist that were not matched by the UI crawl.",
                "tracks": ui_coverage["missing_tracks"],
            }
        )
    closed = ui_coverage.get("closed_folders") or []
    if closed:
        risks.append(
            {
                "severity": "high",
                "code": "closed_folders_in_ui_capture",
                "message": "Closed folders can hide child track UI fields from the crawler.",
                "tracks": sorted(closed),
            }
        )
    return risks


def _confidence(
    tracks: Sequence[Mapping[str, Any]],
    signalpaths: Sequence[Mapping[str, Any]],
    ui_coverage: Mapping[str, Any],
    risks: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    output_capable = [track for track in tracks if _string(track.get("type")) in RECEIVER_TYPES | CLIP_SLOT_TYPES]
    output_covered = [track for track in output_capable if _string(track.get("main_output_signalpath_id"))]
    output_ratio = len(output_covered) / len(output_capable) if output_capable else 1.0
    ui_ratio = (
        ui_coverage["matched_track_count"] / len(tracks)
        if ui_coverage.get("available") and tracks
        else 0.0
    )
    high_risk_count = sum(1 for risk in risks if risk.get("severity") == "high")
    score = 0.45 + (0.35 * output_ratio) + (0.20 * ui_ratio) - (0.15 * high_risk_count)
    score = max(0.0, min(1.0, score))
    if score >= 0.85:
        level = "high"
    elif score >= 0.65:
        level = "medium"
    else:
        level = "low"
    return {
        "level": level,
        "score": round(score, 3),
        "output_signalpath_coverage": round(output_ratio, 3),
        "ui_track_coverage": round(ui_ratio, 3),
        "signalpath_group_count": len(signalpaths),
        "high_risk_count": high_risk_count,
    }


def _generic_role(track: Mapping[str, Any]) -> str:
    explicit = _string(track.get("role"))
    if explicit:
        return explicit
    track_type = _string(track.get("type"))
    if track_type in CLIP_SLOT_TYPES:
        return "audio_clip_slot"
    if track_type == "TType_Aux":
        return "aux_or_bus_receiver"
    if track_type == "TType_RoutingFolder":
        return "routing_folder_receiver"
    if track_type == "TType_BasicFolder":
        return "organization_folder"
    if track_type == "TType_Master":
        return "master_output"
    return "other"


def _receiver_reason(track: Mapping[str, Any]) -> str:
    if track.get("inferred_receive_input"):
        return "inferred_receive_input"
    if STEM_NAME_RE.search(_string(track.get("name"))):
        return "name_hint"
    return "output_capable_receiver_type"


def _signalpath_role(output_name: str, receivers: Sequence[str], audio_sources: Sequence[str]) -> str:
    joined = " ".join([item for item in [output_name, *receivers] if item])
    if STEM_NAME_RE.search(joined):
        return "stem_or_bus_path"
    if len(audio_sources) >= 2:
        return "shared_audio_bus"
    if receivers:
        return "receiver_output_path"
    return "direct_output_path"


def _most_common(values: Sequence[str]) -> str | None:
    if not values:
        return None
    return Counter(values).most_common(1)[0][0]


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
