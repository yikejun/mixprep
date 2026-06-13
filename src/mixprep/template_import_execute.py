"""Apply selected actions from a template import plan to Pro Tools."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import subprocess
import time
from typing import Any, Mapping, Sequence

from mixprep.build_tracks import BuildTracksError, ImportTrack
from mixprep.pt_sdk import PtClient, PtError


OUTPUT_CAPABLE_TYPES = {
    "TType_Audio",
    "TType_Aux",
    "TType_RoutingFolder",
    "TType_Instrument",
    "TType_Master",
}
AUDIO_TRACK_TYPES = {"TType_Audio", "TType_Instrument"}
RECEIVER_TRACK_TYPES = {"TType_Aux", "TType_RoutingFolder"}
SAFE_CREATE_ROUTE_SOURCES = {
    "child_audio_outputs",
    "child_main_receiver_output",
    "sibling_audio_outputs",
    "ui_main_aux_input_bus",
    "ui_named_output_bus",
    "receiver_main_output",
    "global_instrumental_stem",
    "global_classical_music_stem",
    "global_atmos_bed",
    "session_default_output",
}
ROLE_COLOR_INDEXES = {
    "drums": 5,
    "percussion": 6,
    "bass": 9,
    "synth_bass": 10,
    "guitar": 12,
    "rhythm_guitar": 12,
    "lead_guitar": 13,
    "electric_guitar": 13,
    "acoustic_guitar": 11,
    "piano": 17,
    "keys": 18,
    "harpsichord": 17,
    "strings": 20,
    "woodwinds": 21,
    "brass": 7,
    "chinese_folk": 22,
    "world_folk": 22,
    "main_pair": 24,
    "solo": 24,
    "synth_pad": 18,
    "synth_keys": 18,
    "synth_fx": 23,
    "rise_hit": 23,
    "vocals": 15,
    "lead_vocal": 15,
    "backing_vocal": 16,
    "unknown": 1,
    "other": 1,
}


@dataclass(frozen=True)
class AppliedTemplateImportTrack:
    """A Pro Tools audio track created from a template import plan."""

    plan_index: int
    source_path: Path
    track_id: str
    track_name: str
    track_format: str
    signalpath_id: str
    route_signalpath_source: str | None
    route_reference_track_name: str | None
    pan_position: int | None
    pan_rule: str | None
    color_index: int | None


@dataclass(frozen=True)
class AppliedTemplateImportFolder:
    """A Pro Tools basic folder created for a missing semantic category."""

    folder_name: str
    track_id: str


@dataclass(frozen=True)
class TemplateImportApplyResult:
    """Result of applying the mutating subset of a template import plan."""

    created_folders: tuple[AppliedTemplateImportFolder, ...]
    created_tracks: tuple[AppliedTemplateImportTrack, ...]
    import_tracks: tuple[ImportTrack, ...]
    skipped_existing_count: int
    skipped_missing_existing_count: int
    skipped_unroutable_count: int
    route_warning_count: int = 0
    route_warnings: tuple[str, ...] = ()
    pan_warning_count: int = 0
    pan_warnings: tuple[str, ...] = ()
    color_warning_count: int = 0
    color_warnings: tuple[str, ...] = ()


def apply_create_tracks_from_import_plan(
    client: PtClient,
    plan_data: Mapping[str, Any],
    *,
    include_existing_import_targets: bool = False,
) -> TemplateImportApplyResult:
    """Create and route plan items, optionally resolving existing import targets."""
    imports = plan_data.get("imports")
    if not isinstance(imports, Sequence) or isinstance(imports, (str, bytes)):
        raise BuildTracksError("Template import plan must include an 'imports' list.")

    created: list[AppliedTemplateImportTrack] = []
    created_folders: list[AppliedTemplateImportFolder] = []
    created_folder_names: set[str] = set()
    insertion_anchor_by_folder: dict[str, str] = {}
    import_tracks: list[ImportTrack] = []
    skipped_existing = 0
    skipped_missing_existing = 0
    skipped_unroutable = 0
    pan_warnings: list[str] = []
    route_warnings: list[str] = []
    color_warnings: list[str] = []
    deferred_new_folder_tracks: dict[str, list[str]] = {}
    deferred_new_routing_folder_tracks: dict[str, list[str]] = {}
    deferred_new_routing_folder_outputs: dict[str, str] = {}
    available_signalpath_ids = _current_signalpath_ids(client)
    current_route_records: list[dict[str, str]] | None = None

    for index, raw_item in enumerate(imports):
        if not isinstance(raw_item, Mapping):
            continue
        action = _string(raw_item.get("action"))
        if action == "use_existing_track":
            if include_existing_import_targets:
                import_track = _existing_import_track(client, raw_item)
                if import_track is None:
                    skipped_missing_existing += 1
                else:
                    import_tracks.append(import_track)
            else:
                skipped_existing += 1
            continue
        if action != "create_audio_track":
            continue

        track_name = _string(raw_item.get("create_track_name"))
        track_format = _string(raw_item.get("create_track_format")) or "TFormat_Mono"
        signalpath_id = _string(raw_item.get("route_signalpath_id"))
        route_source = _string(raw_item.get("route_signalpath_source"))
        if route_source == "receiver_main_output" and not _string(raw_item.get("route_reference_track_name")):
            skipped_unroutable += 1
            continue
        if signalpath_id and signalpath_id not in available_signalpath_ids and route_source in SAFE_CREATE_ROUTE_SOURCES:
            if current_route_records is None:
                current_route_records = _current_route_records(client)
                available_signalpath_ids.update(
                    record["main_output_signalpath_id"]
                    for record in current_route_records
                    if record["main_output_signalpath_id"]
                )
            resolved_signalpath_id = _resolve_current_route_signalpath_id(raw_item, current_route_records)
            if resolved_signalpath_id:
                signalpath_id = resolved_signalpath_id
        uses_session_default_output = route_source == "session_default_output"
        uses_ui_output_bus = route_source in {"ui_main_aux_input_bus", "ui_named_output_bus"}
        if (
            not track_name
            or (not uses_session_default_output and not uses_ui_output_bus and not signalpath_id)
            or (not uses_session_default_output and not uses_ui_output_bus and signalpath_id not in available_signalpath_ids)
            or route_source not in SAFE_CREATE_ROUTE_SOURCES
        ):
            skipped_unroutable += 1
            continue

        folder_name = _string(raw_item.get("target_folder_name"))
        folder_action = _string(raw_item.get("target_folder_action"))
        if folder_action in {"create_basic_folder", "create_routing_folder"}:
            insertion_after = insertion_anchor_by_folder.get(folder_name)
        else:
            insertion_after = insertion_anchor_by_folder.get(folder_name) or _string(raw_item.get("create_after_track_name"))
        if folder_name and folder_action not in {"create_basic_folder", "create_routing_folder"}:
            _set_track_open(client, folder_name)
        track_id = _create_audio_track(client, track_name, track_format, insertion_after_track_name=insertion_after or None)
        if folder_name:
            insertion_anchor_by_folder[folder_name] = track_name
        if not uses_session_default_output and not uses_ui_output_bus and folder_action != "create_routing_folder":
            route_warning = _set_track_output(client, track_id, signalpath_id)
            if route_warning:
                route_warnings.append(f"{track_name}:{route_warning}")
        pan_position = _optional_int(raw_item.get("pan_position"))
        pan_rule = _string(raw_item.get("pan_rule")) or None
        color_index = _color_index_for_role(_string(raw_item.get("detected_role")))
        if color_index is not None:
            warning = _set_track_color(client, track_id, color_index)
            if warning:
                color_warnings.append(f"{track_name}:{warning}")
        created.append(
            AppliedTemplateImportTrack(
                plan_index=index,
                source_path=_source_path(raw_item, fallback=track_name),
                track_id=track_id,
                track_name=track_name,
                track_format=track_format,
                signalpath_id=signalpath_id,
                route_signalpath_source=route_source or None,
                route_reference_track_name=_string(raw_item.get("route_reference_track_name")) or None,
                pan_position=pan_position,
                pan_rule=pan_rule,
                color_index=color_index,
            )
        )
        import_tracks.append(
            ImportTrack(
                id=track_id,
                name=track_name,
                source_path=_source_path(raw_item, fallback=track_name),
                role=_string(raw_item.get("detected_role")) or "unknown",
                route_role=_string(raw_item.get("route_reference_track_name"))
                or _string(raw_item.get("target_folder_name"))
                or "template",
                signalpath_id=signalpath_id,
            )
        )
        if folder_action == "create_basic_folder" and folder_name:
            deferred_new_folder_tracks.setdefault(folder_name, []).append(track_name)
        if folder_action == "create_routing_folder" and folder_name:
            deferred_new_routing_folder_tracks.setdefault(folder_name, []).append(track_name)
            if signalpath_id:
                deferred_new_routing_folder_outputs.setdefault(folder_name, signalpath_id)

    for folder_name, track_names in deferred_new_folder_tracks.items():
        if folder_name in created_folder_names:
            continue
        folder_id = _move_tracks_to_new_basic_folder(client, track_names, folder_name)
        created_folder_names.add(folder_name)
        created_folders.append(AppliedTemplateImportFolder(folder_name=folder_name, track_id=folder_id))

    for folder_name, track_names in deferred_new_routing_folder_tracks.items():
        if folder_name in created_folder_names:
            continue
        folder_id = _move_tracks_to_new_routing_folder(
            client,
            track_names,
            folder_name,
            output_signalpath_id=deferred_new_routing_folder_outputs.get(folder_name),
        )
        created_folder_names.add(folder_name)
        created_folders.append(AppliedTemplateImportFolder(folder_name=folder_name, track_id=folder_id))

    return TemplateImportApplyResult(
        created_folders=tuple(created_folders),
        created_tracks=tuple(created),
        import_tracks=tuple(import_tracks),
        skipped_existing_count=skipped_existing,
        skipped_missing_existing_count=skipped_missing_existing,
        skipped_unroutable_count=skipped_unroutable,
        route_warning_count=len(route_warnings),
        route_warnings=tuple(route_warnings),
        pan_warning_count=len(pan_warnings),
        pan_warnings=tuple(pan_warnings),
        color_warning_count=len(color_warnings),
        color_warnings=tuple(color_warnings),
    )


def template_import_apply_result_to_dict(result: TemplateImportApplyResult) -> dict[str, Any]:
    """Serialize a template import apply result for CLI JSON output."""
    return {
        "summary": {
            "created_folder_count": len(result.created_folders),
            "created_track_count": len(result.created_tracks),
            "import_target_count": len(result.import_tracks),
            "skipped_existing_count": result.skipped_existing_count,
            "skipped_missing_existing_count": result.skipped_missing_existing_count,
            "skipped_unroutable_count": result.skipped_unroutable_count,
            "route_warning_count": result.route_warning_count,
            "pan_warning_count": result.pan_warning_count,
            "color_warning_count": result.color_warning_count,
        },
        "route_warnings": list(result.route_warnings),
        "pan_warnings": list(result.pan_warnings),
        "color_warnings": list(result.color_warnings),
        "created_folders": [
            {
                "folder_name": item.folder_name,
                "track_id": item.track_id,
            }
            for item in result.created_folders
        ],
        "created_tracks": [
            {
                "plan_index": item.plan_index,
                "source_path": str(item.source_path),
                "track_id": item.track_id,
                "track_name": item.track_name,
                "track_format": item.track_format,
                "signalpath_id": item.signalpath_id,
                "route_signalpath_source": item.route_signalpath_source,
                "route_reference_track_name": item.route_reference_track_name,
                "pan_position": item.pan_position,
                "pan_rule": item.pan_rule,
                "color_index": item.color_index,
            }
            for item in result.created_tracks
        ],
        "import_targets": [
            {
                "track_id": item.id,
                "track_name": item.name,
                "source_path": str(item.source_path),
                "role": item.role,
                "route_role": item.route_role,
                "signalpath_id": item.signalpath_id,
            }
            for item in result.import_tracks
        ],
    }


def _existing_import_track(client: PtClient, item: Mapping[str, Any]) -> ImportTrack | None:
    track_name = _string(item.get("target_track_name"))
    if not track_name:
        return None
    track_id = _find_track_id_by_name(client, track_name)
    if not track_id:
        return None
    return ImportTrack(
        id=track_id,
        name=track_name,
        source_path=_source_path(item, fallback=track_name),
        role=_string(item.get("detected_role")) or "unknown",
        route_role=_string(item.get("parent_folder_name")) or _string(item.get("target_folder_name")) or "existing_track",
        signalpath_id=_string(item.get("route_signalpath_id")),
    )


def _create_basic_folder(client: PtClient, folder_name: str) -> str:
    response = client.call(
        "CId_CreateNewTracks",
        {
            "number_of_tracks": 1,
            "track_name": folder_name,
            "track_format": "TFormat_None",
            "track_type": "TType_BasicFolder",
            "track_timebase": "TTimebase_Samples",
            "insertion_point_position": "TIPoint_Last",
        },
    )
    created_ids = response.get("created_track_ids", []) if isinstance(response, Mapping) else []
    if isinstance(created_ids, list) and created_ids:
        return str(created_ids[0])
    track_id = _find_track_id_by_name(client, folder_name)
    if not track_id:
        raise BuildTracksError(f"Created folder '{folder_name}' was not returned by Pro Tools.")
    return track_id


def _create_routing_folder(client: PtClient, folder_name: str) -> str:
    response = client.call(
        "CId_CreateNewTracks",
        {
            "number_of_tracks": 1,
            "track_name": folder_name,
            "track_format": "TFormat_Stereo",
            "track_type": "TType_RoutingFolder",
            "track_timebase": "TTimebase_Samples",
            "insertion_point_position": "TIPoint_Last",
        },
    )
    created_ids = response.get("created_track_ids", []) if isinstance(response, Mapping) else []
    if isinstance(created_ids, list) and created_ids:
        return str(created_ids[0])
    track_id = _find_track_id_by_name(client, folder_name)
    if not track_id:
        raise BuildTracksError(f"Created routing folder '{folder_name}' was not returned by Pro Tools.")
    return track_id


def _move_tracks_to_new_basic_folder(client: PtClient, track_names: Sequence[str], folder_name: str) -> str:
    clean_track_names = [_string(track_name) for track_name in track_names if _string(track_name)]
    if not clean_track_names:
        raise BuildTracksError(f"Cannot create folder '{folder_name}' without tracks to move.")

    before_names = _current_track_names(client)
    client.call("CId_SelectTracksByName", {"track_names": clean_track_names, "selection_mode": "SMode_Replace"})
    _click_move_selected_tracks_to_new_folder(folder_name=folder_name)

    response = _get_track_list(client)
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        raise BuildTracksError("CId_GetTrackList returned an invalid response after Move To New Folder.")

    folder_track = _new_basic_folder_track(tracks, before_names)
    if folder_track is None:
        parent_name = _parent_folder_for_track(tracks, clean_track_names[0])
        folder_track = _track_by_name(tracks, parent_name) if parent_name else None
    if folder_track is None:
        return _create_basic_folder(client, folder_name)

    folder_id = _string(folder_track.get("id")) or _string(folder_track.get("id_compressed"))
    current_name = _string(folder_track.get("name"))
    if not folder_id or not current_name:
        raise BuildTracksError(f"Pro Tools returned an incomplete folder record for '{folder_name}'.")
    if current_name != folder_name:
        client.call(
            "CId_RenameTargetTrack",
            {"track_id": folder_id, "current_name": current_name, "new_name": folder_name},
        )
    return folder_id


def _move_tracks_to_new_routing_folder(
    client: PtClient,
    track_names: Sequence[str],
    folder_name: str,
    *,
    output_signalpath_id: str | None = None,
) -> str:
    clean_track_names = [_string(track_name) for track_name in track_names if _string(track_name)]
    if not clean_track_names:
        raise BuildTracksError(f"Cannot create routing folder '{folder_name}' without tracks to move.")

    before_names = _current_track_names(client)
    client.call("CId_SelectTracksByName", {"track_names": clean_track_names, "selection_mode": "SMode_Replace"})
    _click_move_selected_tracks_to_new_folder(folder_type="routing", route_tracks=True, folder_name=folder_name)

    response = _get_track_list(client)
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        raise BuildTracksError("CId_GetTrackList returned an invalid response after Move To New Routing Folder.")

    folder_track = _new_folder_track(tracks, before_names, folder_type="TType_RoutingFolder")
    if folder_track is None:
        parent_name = _parent_folder_for_track(tracks, clean_track_names[0])
        folder_track = _track_by_name(tracks, parent_name) if parent_name else None
    if folder_track is None:
        raise BuildTracksError(f"Pro Tools did not create a routing folder for '{folder_name}'.")

    folder_id = _string(folder_track.get("id")) or _string(folder_track.get("id_compressed"))
    current_name = _string(folder_track.get("name"))
    if not folder_id or not current_name:
        raise BuildTracksError(f"Pro Tools returned an incomplete routing folder record for '{folder_name}'.")
    if current_name != folder_name:
        client.call(
            "CId_RenameTargetTrack",
            {"track_id": folder_id, "current_name": current_name, "new_name": folder_name},
        )
    if output_signalpath_id:
        warning = _set_track_output(client, folder_id, output_signalpath_id)
        if warning:
            raise BuildTracksError(f"Created routing folder '{folder_name}' output routing failed: {warning}")
    return folder_id


def _click_move_selected_tracks_to_new_folder(
    *,
    folder_type: str = "basic",
    route_tracks: bool = False,
    folder_name: str | None = None,
) -> None:
    route_checkbox_state = "1" if route_tracks else "0"
    type_script: list[str] = []
    if folder_type == "routing":
        type_script = [
            'tell window "Move To New Folder" to perform action "AXShowMenu" of pop up button 1',
            "delay 0.2",
            "set clickedIt to false",
            "repeat with w in windows",
            "repeat with e in UI elements of w",
            "try",
            'if role of e is "AXMenuItem" and name of e is "Routing Folder" and clickedIt is false then',
            "click e",
            "set clickedIt to true",
            "exit repeat",
            "end if",
            "end try",
            "end repeat",
            "if clickedIt then exit repeat",
            "end repeat",
            "delay 0.2",
        ]
    script_parts = [
        'tell application "Pro Tools" to activate',
        'tell application "System Events" to tell process "Pro Tools"',
        "set frontmost to true",
        "delay 0.2",
        'click menu item "Move to New Folder..." of menu 1 of menu bar item "Track" of menu bar 1',
        "delay 0.4",
        *type_script,
        'tell window "Move To New Folder"',
        *_move_to_folder_name_script(folder_name),
        'try',
        f'if value of checkbox "Route Tracks to New Folder" is not {route_checkbox_state} then click checkbox "Route Tracks to New Folder"',
        'end try',
        'click button "Create"',
        'end tell',
        'end tell',
    ]
    command: list[str] = ["osascript"]
    for part in script_parts:
        command.extend(["-e", part])
    last_error: Exception | None = None
    last_stderr = ""
    for _ in range(3):
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=20)
            return
        except (OSError, subprocess.SubprocessError) as exc:
            last_error = exc
            if isinstance(exc, subprocess.CalledProcessError):
                last_stderr = exc.stderr.strip()
            _dismiss_move_to_new_folder_dialog()
            time.sleep(0.5)
    detail = f": {last_stderr}" if last_stderr else f": {last_error}"
    raise BuildTracksError(f"Pro Tools Move To New Folder automation failed{detail}") from last_error


def _move_to_folder_name_script(folder_name: str | None) -> list[str]:
    clean_name = _string(folder_name)
    if not clean_name:
        return []
    value = _applescript_string(clean_name)
    return [
        "try",
        f"set the clipboard to {value}",
        "set focused of text field 1 to true",
        "delay 0.1",
        'keystroke "a" using command down',
        'keystroke "v" using command down',
        "delay 0.1",
        f"set value of text field 1 to {value}",
        "end try",
    ]


def _applescript_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _dismiss_move_to_new_folder_dialog() -> None:
    command = [
        "osascript",
        "-e",
        'tell application "System Events" to tell process "Pro Tools" to key code 53',
    ]
    subprocess.run(command, capture_output=True, text=True, timeout=5)


def _new_basic_folder_track(tracks: Sequence[Any], before_names: set[str]) -> Mapping[str, Any] | None:
    return _new_folder_track(tracks, before_names, folder_type="TType_BasicFolder")


def _new_folder_track(tracks: Sequence[Any], before_names: set[str], *, folder_type: str) -> Mapping[str, Any] | None:
    for track in tracks:
        if not isinstance(track, Mapping):
            continue
        if _string(track.get("type")) == folder_type and _string(track.get("name")) not in before_names:
            return track
    return None


def _parent_folder_for_track(tracks: Sequence[Any], track_name: str) -> str | None:
    track = _track_by_name(tracks, track_name)
    if track is None:
        return None
    return _string(track.get("parent_folder_name")) or None


def _track_by_name(tracks: Sequence[Any], track_name: str | None) -> Mapping[str, Any] | None:
    if not track_name:
        return None
    for track in tracks:
        if isinstance(track, Mapping) and _string(track.get("name")) == track_name:
            return track
    return None


def _source_path(item: Mapping[str, Any], *, fallback: str) -> Path:
    path = Path(_string(item.get("source_path")) or fallback).expanduser()
    return path if path.is_absolute() else path.resolve()


def _create_audio_track(
    client: PtClient,
    track_name: str,
    track_format: str,
    *,
    insertion_after_track_name: str | None = None,
) -> str:
    body = {
        "number_of_tracks": 1,
        "track_name": track_name,
        "track_format": track_format,
        "track_type": "TType_Audio",
        "track_timebase": "TTimebase_Samples",
        "insertion_point_position": "TIPoint_After" if insertion_after_track_name else "TIPoint_Last",
    }
    if insertion_after_track_name:
        body["insertion_point_track_name"] = insertion_after_track_name
    response = client.call(
        "CId_CreateNewTracks",
        body,
    )
    created_ids = response.get("created_track_ids", []) if isinstance(response, Mapping) else []
    if isinstance(created_ids, list) and created_ids:
        return str(created_ids[0])
    track_id = _find_track_id_by_name(client, track_name)
    if not track_id:
        raise BuildTracksError(f"Created track '{track_name}' was not returned by Pro Tools.")
    return track_id


def _set_track_open(client: PtClient, track_name: str) -> None:
    try:
        client.call("CId_SetTrackOpenState", {"track_names": [track_name], "enabled": True})
    except PtError:
        return


def _current_signalpath_ids(client: PtClient) -> set[str]:
    track_ids = _current_track_ids(client)
    if not track_ids:
        return set()
    try:
        response = client.call("CId_GetTrackMainOutputAssignments", {"track_ids": track_ids})
    except PtError:
        return _current_signalpath_ids_one_track_at_a_time(client, track_ids)
    return _signalpath_ids_from_output_response(response)


def _current_signalpath_ids_one_track_at_a_time(client: PtClient, track_ids: Sequence[str]) -> set[str]:
    found: set[str] = set()
    for track_id in track_ids:
        try:
            response = client.call("CId_GetTrackMainOutputAssignments", {"track_ids": [track_id]})
        except PtError:
            continue
        found.update(_signalpath_ids_from_output_response(response))
    return found


def _signalpath_ids_from_output_response(response: Any) -> set[str]:
    found: set[str] = set()
    if not isinstance(response, Mapping):
        return found

    signalpath_ids = response.get("signalpath_ids")
    if isinstance(signalpath_ids, list):
        found.update(_string(value) for value in signalpath_ids)

    for key in ("output_assignment_list", "track_output_assignments", "main_output_assignments", "assignments"):
        records = response.get(key)
        if not isinstance(records, list):
            continue
        for record in records:
            if not isinstance(record, Mapping):
                continue
            found.add(
                _string(record.get("output_signalpath_id"))
                or _string(record.get("signalpath_id"))
                or _string(record.get("output_path_id"))
            )
    return {signalpath_id for signalpath_id in found if signalpath_id}


def _current_route_records(client: PtClient) -> list[dict[str, str]]:
    response = _get_track_list(client)
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        return []
    records: list[dict[str, str]] = []
    for track in tracks:
        if not isinstance(track, Mapping):
            continue
        track_id = _string(track.get("id")) or _string(track.get("id_compressed"))
        if not track_id:
            continue
        output_id = ""
        try:
            output = client.call("CId_GetTrackMainOutputAssignments", {"track_ids": [track_id]})
        except PtError:
            output = None
        output_ids = _signalpath_ids_from_output_response(output)
        if output_ids:
            output_id = sorted(output_ids)[0]
        records.append(
            {
                "id": track_id,
                "name": _string(track.get("name")),
                "type": _string(track.get("type")),
                "parent_folder_name": _string(track.get("parent_folder_name")),
                "main_output_signalpath_id": output_id,
            }
        )
    return records


def _resolve_current_route_signalpath_id(item: Mapping[str, Any], records: Sequence[Mapping[str, str]]) -> str | None:
    route_source = _string(item.get("route_signalpath_source"))
    reference_name = _string(item.get("route_reference_track_name"))
    if route_source == "child_audio_outputs":
        return _most_common_child_output(records, parent_name=reference_name, child_types=AUDIO_TRACK_TYPES)
    if route_source == "child_main_receiver_output":
        return _most_common_child_output(
            records,
            parent_name=reference_name,
            child_types=RECEIVER_TRACK_TYPES,
            main_like_only=True,
        )
    if route_source == "sibling_audio_outputs":
        return _most_common_sibling_audio_output(records, reference_name=reference_name)
    if route_source == "receiver_main_output":
        return _current_receiver_output(records, reference_name=reference_name)
    if route_source in {"global_instrumental_stem", "global_classical_music_stem", "global_atmos_bed"}:
        return _current_global_music_route_signalpath(records, expected_source=route_source)
    return None


def _most_common_child_output(
    records: Sequence[Mapping[str, str]],
    *,
    parent_name: str,
    child_types: set[str],
    main_like_only: bool = False,
) -> str | None:
    if not parent_name:
        return None
    output_ids = [
        _string(record.get("main_output_signalpath_id"))
        for record in records
        if _string(record.get("parent_folder_name")) == parent_name
        and _string(record.get("type")) in child_types
        and (not main_like_only or _is_main_like_receiver_name(_string(record.get("name"))))
        and _string(record.get("main_output_signalpath_id"))
    ]
    if not output_ids:
        return None
    return Counter(output_ids).most_common(1)[0][0]


def _most_common_sibling_audio_output(
    records: Sequence[Mapping[str, str]],
    *,
    reference_name: str,
) -> str | None:
    if not reference_name:
        return None
    receiver = next((record for record in records if _string(record.get("name")) == reference_name), None)
    if receiver is None:
        return None
    parent = _string(receiver.get("parent_folder_name"))
    if not parent:
        return None
    output_ids = [
        _string(record.get("main_output_signalpath_id"))
        for record in records
        if _string(record.get("parent_folder_name")) == parent
        and _string(record.get("type")) in AUDIO_TRACK_TYPES
        and _string(record.get("main_output_signalpath_id"))
    ]
    if not output_ids:
        return None
    return Counter(output_ids).most_common(1)[0][0]


def _current_receiver_output(
    records: Sequence[Mapping[str, str]],
    *,
    reference_name: str,
) -> str | None:
    if not reference_name:
        return None
    for record in records:
        if _string(record.get("name")) == reference_name:
            return _string(record.get("main_output_signalpath_id")) or None
    return None


def _current_global_music_route_signalpath(
    records: Sequence[Mapping[str, str]],
    *,
    expected_source: str,
) -> str | None:
    groups: dict[str, list[Mapping[str, str]]] = {}
    for record in records:
        signalpath_id = _string(record.get("main_output_signalpath_id"))
        if signalpath_id:
            groups.setdefault(signalpath_id, []).append(record)
    if not groups:
        return None

    has_ins = any(_normalize_role(_string(record.get("name"))) == "ins" for record in records)
    scored: list[tuple[int, str, str]] = []
    for signalpath_id, members in groups.items():
        names = [_string(record.get("name")) for record in members]
        types = {_string(record.get("type")) for record in members}
        if "TType_Master" in types:
            continue
        audio_count = sum(1 for record in members if _string(record.get("type")) in AUDIO_TRACK_TYPES)
        receiver_count = sum(1 for record in members if _string(record.get("type")) in RECEIVER_TRACK_TYPES)

        if expected_source == "global_atmos_bed":
            bed_score = sum(1 for name in names if "bed" in name.lower())
            if bed_score:
                scored.append((100 + bed_score * 4 + audio_count + receiver_count, signalpath_id, expected_source))
            continue

        score = audio_count * 4 + receiver_count
        instrumental_score = sum(3 for name in names if _looks_instrumental(name))
        score += instrumental_score
        score -= sum(8 for name in names if _looks_vocal(name))
        score -= sum(12 for name in names if _looks_master_or_print(name))
        if expected_source == "global_instrumental_stem" and has_ins and score > 0:
            scored.append((score, signalpath_id, expected_source))
            continue
        receiver_names = [
            name
            for name, record in zip(names, members)
            if _string(record.get("type")) in RECEIVER_TRACK_TYPES and _looks_instrumental(name)
        ]
        if (
            expected_source == "global_classical_music_stem"
            and not has_ins
            and receiver_count >= 2
            and len(receiver_names) >= 2
            and instrumental_score > 0
        ):
            scored.append((score, signalpath_id, expected_source))

    if not scored:
        return None
    return max(scored, key=lambda item: (item[0], item[1]))[1]


def _current_track_ids(client: PtClient) -> list[str]:
    response = _get_track_list(client)
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        return []
    track_ids: list[str] = []
    for track in tracks:
        if not isinstance(track, Mapping):
            continue
        track_type = _string(track.get("type"))
        if track_type and track_type not in OUTPUT_CAPABLE_TYPES:
            continue
        track_id = _string(track.get("id")) or _string(track.get("id_compressed"))
        if track_id:
            track_ids.append(track_id)
    return track_ids


def _find_track_id_by_name(client: PtClient, track_name: str) -> str | None:
    response = _get_track_list(client)
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        return None
    for track in tracks:
        if not isinstance(track, Mapping):
            continue
        if _string(track.get("name")) == track_name:
            return _string(track.get("id")) or _string(track.get("id_compressed"))
    return None


def _current_track_names(client: PtClient) -> set[str]:
    response = _get_track_list(client)
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        return set()
    return {_string(track.get("name")) for track in tracks if isinstance(track, Mapping) and _string(track.get("name"))}


def _is_main_like_receiver_name(name: str) -> bool:
    normalized = _normalize_role(name)
    return normalized in {"main", "amb"} or normalized.startswith("main_") or normalized.startswith("amb_")


def _looks_instrumental(value: str) -> bool:
    normalized = _normalize_role(value)
    return any(
        token in normalized
        for token in (
            "ins",
            "inst",
            "instrument",
            "strings",
            "string",
            "st",
            "ww",
            "wood",
            "brass",
            "bs",
            "perc",
            "prec",
            "piano",
            "bass",
            "gtr",
            "guitar",
        )
    )


def _looks_vocal(value: str) -> bool:
    normalized = _normalize_role(value)
    return any(token in normalized for token in ("vox", "voc", "vocal", "leadvox", "bgv"))


def _looks_master_or_print(value: str) -> bool:
    normalized = _normalize_role(value)
    return any(token in normalized for token in ("master", "print", "mixbus", "mix_bus", "stem"))


def _normalize_role(value: str) -> str:
    return "".join(char.lower() if char.isalnum() else "_" for char in value).strip("_")


def _get_track_list(client: PtClient) -> Any:
    return client.call(
        "CId_GetTrackList",
        {
            "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
            "is_filter_list_additive": True,
            "pagination_request": {"limit": 0, "offset": 0},
        },
    )


def _set_track_output(client: PtClient, track_id: str, signalpath_id: str) -> str | None:
    try:
        client.call(
            "CId_SetTrackMainOutputAssignments",
            {"track_ids": [track_id], "signalpath_ids": [signalpath_id]},
        )
    except PtError as exc:
        return f"PTSL track output write failed: {exc}"
    return None


def _set_track_pan(client: PtClient, track_id: str, pan_position: int) -> str | None:
    _ = (client, track_id, pan_position)
    return "PTSL pan write command is unavailable; use the Swift AX pan helper after track creation"


def _set_track_color(client: PtClient, track_id: str, color_index: int) -> str | None:
    try:
        client.call("CId_SetTrackColor", {"track_ids": [track_id], "color_index": color_index})
    except PtError as exc:
        return f"PTSL track color write failed: {exc}"
    return None


def _color_index_for_role(role: str) -> int | None:
    normalized = _normalize_role(role)
    return ROLE_COLOR_INDEXES.get(normalized, ROLE_COLOR_INDEXES.get("unknown"))


def _optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""
