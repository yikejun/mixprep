"""Merge PTSL template indexes with UI-sourced Pro Tools observations."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from mixprep.export_stems import channels_for_format
from mixprep.pt_sdk import PtCommandError, PtError


class TemplateIndexError(ValueError):
    """Raised when a template index or UI capture cannot be merged."""


UI_TRACK_FIELDS = {
    "ui_track_type",
    "ui_folder_state",
    "ui_main_input",
    "ui_main_output",
    "ui_main_output_raw",
    "ui_main_output_confidence",
    "ui_object_assignment",
    "ui_object_assignment_raw",
    "ui_object_assignment_confidence",
    "object_classification",
}

OUTPUT_CAPABLE_TYPES = {
    "TType_Audio",
    "TType_Aux",
    "TType_RoutingFolder",
    "TType_Instrument",
    "TType_Master",
}

RECEIVER_NAME_RE = re.compile(r"(^|[_\s.-])(main|amb|ambient|stem|bed)([_\s.-]|\d|$)", re.IGNORECASE)


class TemplateIndexClient(Protocol):
    """Minimal client surface needed for read-only template indexing."""

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Call a PTSL method."""


def load_json_mapping(path: str | Path) -> dict[str, Any]:
    """Load a JSON file expected to contain a top-level object."""
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TemplateIndexError(f"JSON file not found: {source}") from exc
    except json.JSONDecodeError as exc:
        raise TemplateIndexError(f"Invalid JSON in {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise TemplateIndexError(f"JSON file must contain an object: {source}")
    return data


def write_json_mapping(data: Mapping[str, Any], path: str | Path) -> Path:
    """Write a JSON object with MixPrep's stable formatting."""
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output


def read_current_template_index(client: TemplateIndexClient, *, label: str) -> dict[str, Any]:
    """Read a safe, read-only index of the currently open Pro Tools template/session."""
    session = _optional_call(client, "CId_GetSessionName", {})
    response = client.call(
        "CId_GetTrackList",
        {
            "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
            "is_filter_list_additive": True,
            "pagination_request": {"limit": 0, "offset": 0},
        },
    )
    raw_tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    tracks = [track for track in raw_tracks if isinstance(track, Mapping)]
    assignments = read_output_assignments(client, tracks)
    signalpath_to_sources = collect_signalpath_sources(assignments)

    indexed_tracks = []
    for track in tracks:
        track_id = _track_id(track)
        name = _string(track.get("name"))
        track_type = _string(track.get("type"))
        track_format = _string(track.get("format"))
        assignment = assignments.get(track_id, {})
        signalpath_id = assignment.get("signalpath_id")
        shared_signalpath_tracks = [
            item
            for item in signalpath_to_sources.get(signalpath_id, [])
            if isinstance(signalpath_id, str) and item != name
        ]
        inferred_input = infer_input(name, track_type, shared_signalpath_tracks)
        indexed_tracks.append(
            {
                "index": track.get("index"),
                "id": track_id,
                "id_compressed": _string(track.get("id_compressed")),
                "name": name,
                "type": track_type,
                "format": track_format,
                "channel_count": channels_for_format(track_format),
                "parent_folder_name": _string(track.get("parent_folder_name")) or None,
                "parent_folder_id": _string(track.get("parent_folder_id")) or None,
                "timebase": _string(track.get("timebase")) or None,
                "height": _string(track.get("height")) or None,
                "contains_clips": bool((track.get("track_attributes") or {}).get("contains_clips"))
                if isinstance(track.get("track_attributes"), Mapping)
                else False,
                "main_input": None,
                "main_input_source": "unavailable_in_current_ptsl_proto",
                "inferred_receive_input": inferred_input,
                "main_output": assignment.get("output_name"),
                "main_output_signalpath_id": signalpath_id,
                "output_read_status": assignment.get("status", "not_requested"),
                "output_read_error": assignment.get("error"),
                "shares_output_signalpath_with": shared_signalpath_tracks,
                "role": classify_template_track_role(name, track_type, shared_signalpath_tracks),
            }
        )

    summary = summarize_template_index(label, session, indexed_tracks)
    return {
        "label": label,
        "read_at": datetime.now(timezone.utc).isoformat(),
        "session": session,
        "ptsl_capabilities": {
            "track_name_type_format_folder": "read_from_CId_GetTrackList",
            "main_output": "read_from_CId_GetTrackMainOutputAssignments_when_supported",
            "main_input": "not_exposed_by_current_generated_PTSL_proto",
            "inferred_receive_input": "derived_from_shared_signalpath_ids_and_receiver_name_patterns",
        },
        "summary": summary,
        "tracks": indexed_tracks,
    }


def read_output_assignments(
    client: TemplateIndexClient,
    tracks: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Read main output assignments for PTSL output-capable track types."""
    assignments: dict[str, dict[str, Any]] = {}
    for track in tracks:
        track_id = _track_id(track)
        track_type = _string(track.get("type"))
        if not track_id:
            continue
        if track_type not in OUTPUT_CAPABLE_TYPES:
            assignments[track_id] = {"status": "skipped_unsupported_track_type"}
            continue
        try:
            response = client.call("CId_GetTrackMainOutputAssignments", {"track_ids": [track_id]})
        except PtCommandError as exc:
            assignments[track_id] = {"status": "unsupported_or_empty", "error": str(exc)}
            continue
        record = assignment_for_response(response, track_id)
        record = record or {"status": "read_but_empty"}
        record["track_name"] = _string(track.get("name"))
        assignments[track_id] = record
    return assignments


def assignment_for_response(response: Any, requested_track_id: str) -> dict[str, Any] | None:
    """Normalize one PTSL main-output assignment response."""
    if not isinstance(response, Mapping):
        return None
    signalpath_ids = response.get("signalpath_ids")
    output_names = response.get("output_names")
    if isinstance(signalpath_ids, list):
        return {
            "status": "ok",
            "signalpath_id": _list_string(signalpath_ids, 0),
            "output_name": _list_string(output_names, 0) if isinstance(output_names, list) else None,
        }
    for assignment in extract_assignment_records(response):
        track_id = assignment_value(assignment, "track_id", "id", "trackId")
        if track_id and track_id != requested_track_id:
            continue
        return {
            "status": "ok",
            "signalpath_id": assignment_value(
                assignment,
                "output_signalpath_id",
                "signalpath_id",
                "output_path_id",
                "id",
            ),
            "output_name": assignment_value(
                assignment,
                "output_name",
                "signalpath_name",
                "output_path_name",
                "name",
            ),
        }
    return None


def extract_assignment_records(response: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Return assignment records regardless of the PTSL response shape."""
    for key in ("output_assignment_list", "track_output_assignments", "main_output_assignments", "assignments"):
        value = response.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, Mapping)]
    if "output_signalpath_id" in response or "signalpath_id" in response:
        return [response]
    return []


def collect_signalpath_sources(assignments: Mapping[str, Mapping[str, Any]]) -> dict[str, list[str]]:
    """Group source track names by captured output signal path id."""
    sources: dict[str, list[str]] = defaultdict(list)
    for assignment in assignments.values():
        source_name = assignment.get("track_name")
        signalpath_id = assignment.get("signalpath_id")
        if isinstance(source_name, str) and isinstance(signalpath_id, str) and signalpath_id:
            sources[signalpath_id].append(source_name)
    return dict(sources)


def infer_input(name: str, track_type: str, shared_signalpath_tracks: Sequence[str]) -> dict[str, Any] | None:
    """Infer a receiver input from tracks sharing the same output signal path."""
    if track_type not in {"TType_Aux", "TType_RoutingFolder"}:
        return None
    if track_type == "TType_Aux" and not RECEIVER_NAME_RE.search(name):
        return None
    sources = [item for item in shared_signalpath_tracks if item != name]
    if sources:
        return {"name": name, "source": "inferred_from_shared_output_signalpath", "from_tracks": sources}
    if RECEIVER_NAME_RE.search(name):
        return {"name": name, "source": "name_pattern_pending_child_audio_tracks", "from_tracks": []}
    return None


def classify_template_track_role(name: str, track_type: str, shared_signalpath_tracks: Sequence[str]) -> str:
    """Classify a template track's practical role for MixPrep planning."""
    if track_type == "TType_Audio":
        return "audio_clip_slot"
    if track_type == "TType_Aux":
        return "aux_receiver_pending_child_audio" if infer_input(name, track_type, shared_signalpath_tracks) else "aux_return"
    if track_type == "TType_RoutingFolder":
        return "routing_folder_receiver"
    if track_type == "TType_BasicFolder":
        return "organization_folder"
    if track_type == "TType_Master":
        return "master_output"
    return "other"


def summarize_template_index(label: str, session: Any, tracks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Build the compact summary stored beside a full template index."""
    by_type = Counter(track.get("type") for track in tracks)
    by_format = Counter(track.get("format") for track in tracks)
    roles = Counter(track.get("role") for track in tracks)
    pending_receivers = [
        {
            "name": track.get("name"),
            "type": track.get("type"),
            "format": track.get("format"),
            "channel_count": track.get("channel_count"),
            "parent_folder_name": track.get("parent_folder_name"),
            "inferred_receive_input": track.get("inferred_receive_input"),
            "main_output": track.get("main_output"),
            "main_output_signalpath_id": track.get("main_output_signalpath_id"),
        }
        for track in tracks
        if track.get("role") in {"aux_receiver_pending_child_audio", "routing_folder_receiver"}
    ]
    audio_clip_slots = [
        {
            "name": track.get("name"),
            "format": track.get("format"),
            "channel_count": track.get("channel_count"),
            "parent_folder_name": track.get("parent_folder_name"),
            "main_output": track.get("main_output"),
            "main_output_signalpath_id": track.get("main_output_signalpath_id"),
        }
        for track in tracks
        if track.get("role") == "audio_clip_slot"
    ]
    return {
        "label": label,
        "session": session,
        "track_count": len(tracks),
        "by_type": dict(sorted(by_type.items())),
        "by_format": dict(sorted(by_format.items())),
        "roles": dict(sorted(roles.items())),
        "audio_clip_slot_count": len(audio_clip_slots),
        "pending_receiver_count": len(pending_receivers),
        "audio_clip_slots": audio_clip_slots,
        "pending_receivers": pending_receivers,
    }


def merge_template_index_with_ui(
    template_index: Mapping[str, Any],
    ui_capture: Mapping[str, Any],
    *,
    include_raw_ui_observations: bool = False,
) -> dict[str, Any]:
    """Return a copy of a PTSL template index enriched with UI observations.

    Matching is intentionally by exact track name. The UI layer is a supplement
    for fields that PTSL cannot currently expose, so PTSL fields are not
    overwritten.
    """
    tracks = template_index.get("tracks")
    if not isinstance(tracks, list):
        raise TemplateIndexError("Template index must include a 'tracks' list.")
    observations = _ui_observations(ui_capture)

    merged = deepcopy(dict(template_index))
    merged_tracks = merged.get("tracks")
    if not isinstance(merged_tracks, list):
        raise TemplateIndexError("Template index must include a 'tracks' list.")

    ui_by_track = _observations_by_track(observations)
    skipped = sorted(
        _string(observation.get("track"))
        for observation in observations
        if _is_not_template_evidence(observation) and _string(observation.get("track"))
    )
    matched: list[str] = []
    object_candidates: list[str] = []

    for track in merged_tracks:
        if not isinstance(track, dict):
            continue
        name = _string(track.get("name"))
        observation = ui_by_track.get(name)
        if not observation:
            track["ui_capture_status"] = "missing_from_ui_capture"
            track["ui_object_assignment_confidence"] = "missing_from_ui_capture"
            continue
        matched.append(name)
        ui_fields = _normalize_ui_fields(observation)
        track.update(ui_fields)
        track["ui_capture_status"] = "matched"
        track["ui_source"] = _string(ui_capture.get("source")) or "ui_capture"
        track["ui_capture_type"] = _string(ui_capture.get("capture_type")) or None
        if track.get("object_classification") == "renderer_object_candidate":
            object_candidates.append(name)

    matched_set = set(matched)
    unmatched = sorted(name for name in ui_by_track if name not in matched_set)
    template_track_names = sorted(_string(track.get("name")) for track in merged_tracks if isinstance(track, Mapping))
    missing = sorted(name for name in template_track_names if name and name not in matched_set)
    closed_folders = sorted(
        name
        for name in matched
        if isinstance(ui_by_track.get(name), Mapping) and _string(ui_by_track[name].get("ui_folder_state")) == "closed"
    )
    ui_merge = {
        "source": _string(ui_capture.get("source")) or None,
        "capture_type": _string(ui_capture.get("capture_type")) or None,
        "matched_track_count": len(matched),
        "matched_tracks": matched,
        "unmatched_ui_track_count": len(unmatched),
        "unmatched_ui_tracks": unmatched,
        "missing_ui_track_count": len(missing),
        "missing_ui_tracks": missing,
        "closed_folder_count": len(closed_folders),
        "closed_folders": closed_folders,
        "ui_coverage_complete": len(missing) == 0,
        "skipped_not_template_evidence_count": len(skipped),
        "skipped_not_template_evidence_tracks": skipped,
        "renderer_object_candidate_count": len(object_candidates),
        "renderer_object_candidates": object_candidates,
    }
    if include_raw_ui_observations:
        ui_merge["raw_observations"] = observations

    existing_capabilities = merged.get("ptsl_capabilities")
    if isinstance(existing_capabilities, dict):
        existing_capabilities = dict(existing_capabilities)
    else:
        existing_capabilities = {}
    existing_capabilities.update(
        {
            "ui_main_input": "merged_from_pro_tools_ui_capture_when_available",
            "ui_main_output": "merged_from_pro_tools_ui_capture_when_available",
            "ui_object_assignment": "merged_from_pro_tools_ui_capture_when_available",
        }
    )
    merged["ptsl_capabilities"] = existing_capabilities
    merged["ui_merge"] = ui_merge
    return merged


def _ui_observations(ui_capture: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    observations = ui_capture.get("observations")
    if observations is None:
        observations = ui_capture.get("object_column_observations")
    if not isinstance(observations, list):
        raise TemplateIndexError("UI capture must include an 'observations' or 'object_column_observations' list.")
    return [item for item in observations if isinstance(item, Mapping)]


def _observations_by_track(observations: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    by_track: dict[str, Mapping[str, Any]] = {}
    for observation in observations:
        if _is_not_template_evidence(observation):
            continue
        track = _string(observation.get("track"))
        if not track:
            continue
        by_track[track] = observation
    return by_track


def _normalize_ui_fields(observation: Mapping[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key in UI_TRACK_FIELDS:
        value = observation.get(key)
        if value is None:
            continue
        target_key = key
        if key == "ui_main_output_raw":
            target_key = "ui_main_output"
        elif key == "ui_object_assignment_raw":
            target_key = "ui_object_assignment"
        fields[target_key] = value
    if "object_classification" not in fields:
        output = _string(fields.get("ui_main_output"))
        object_assignment = _string(fields.get("ui_object_assignment"))
        if output.lower().startswith("bed ") and object_assignment.lower() == "no object":
            fields["object_classification"] = "renderer_bed_route"
    return fields


def _is_not_template_evidence(observation: Mapping[str, Any]) -> bool:
    return _string(observation.get("classification")) == "not_template_evidence" or _string(
        observation.get("object_classification")
    ) == "not_template_evidence"


def _optional_call(client: TemplateIndexClient, method: str, body: Mapping[str, Any]) -> Any:
    try:
        return client.call(method, dict(body))
    except PtError:
        return None


def _track_id(track: Mapping[str, Any]) -> str:
    return _string(track.get("id")) or _string(track.get("id_compressed"))


def _list_string(values: Sequence[Any], index: int) -> str | None:
    if index >= len(values):
        return None
    value = values[index]
    return value.strip() if isinstance(value, str) and value.strip() else None


def assignment_value(assignment: Mapping[str, Any], *keys: str) -> str | None:
    """Read the first non-empty assignment field from a list of candidate keys."""
    for key in keys:
        value = assignment.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value is not None and not isinstance(value, (list, dict)):
            text = str(value).strip()
            if text:
                return text
    return None


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
