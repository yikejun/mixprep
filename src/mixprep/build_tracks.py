"""Create preset-routed audio import tracks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from mixprep.classify_files import ClassifiedAudioFile
from mixprep.pt_sdk import PtClient, PtError
from mixprep.template_presets import TemplatePreset, TrackTargetSpec


class BuildTracksError(PtError):
    """Raised when MixPrep cannot create or route tracks."""


@dataclass(frozen=True)
class CreatedTrack:
    """A Pro Tools track created or resolved by MixPrep."""

    id: str
    name: str
    format: str
    type: str
    signalpath_id: str | None = None


@dataclass(frozen=True)
class TemplateRoute:
    """Resolved output path for a semantic routing target."""

    role: str
    folder_name: str
    signalpath_id: str
    output_name: str | None
    expected_format: str

    @property
    def reference_track_name(self) -> str:
        """Backward-friendly alias for the target routing folder name."""
        return self.folder_name

    @property
    def signalpath_name(self) -> str:
        """Alias for the resolved output signal path name."""
        return self.output_name or self.folder_name


@dataclass(frozen=True)
class TrackOutputAssignment:
    """Resolved main output assignment for one template track."""

    track_id: str | None
    track_name: str | None
    signalpath_id: str | None
    output_name: str | None


@dataclass(frozen=True)
class ImportTrack:
    """A newly created Pro Tools audio track for one source file."""

    id: str
    name: str
    source_path: Path
    role: str
    route_role: str
    signalpath_id: str


@dataclass(frozen=True)
class ImportTrackSpec:
    """Explicit import track request used by tests and orchestration code."""

    name: str
    role: str
    source_path: Path | None = None
    channel_count: int | None = None


@dataclass(frozen=True)
class BuildTracksResult:
    """Result of resolving template routes and creating import tracks."""

    routes: dict[str, TemplateRoute]
    import_tracks: tuple[ImportTrack, ...]
    folders: tuple[CreatedTrack, ...] = ()
    verification: Mapping[str, Any] | None = None

    @property
    def tracks(self) -> tuple[ImportTrack, ...]:
        """Backward-friendly alias for created import tracks."""
        return self.import_tracks


def build_import_tracks(
    client: PtClient,
    preset: TemplatePreset,
    audio_files: Sequence[ClassifiedAudioFile | ImportTrackSpec],
) -> BuildTracksResult:
    """Create import tracks and route them to existing template signal paths."""
    routes = resolve_template_routes(client, preset)
    created: list[ImportTrack] = []

    for item in audio_files:
        audio_file = _coerce_audio_file(item)
        route_role = _route_role_for_file(audio_file, preset.track_build_specs.targets)
        target = preset.track_build_specs.targets[route_role]
        route = routes[route_role]
        track_name = _import_track_name(audio_file)
        track_id = _create_audio_track(client, track_name, target.format)
        _set_track_output(client, track_id, route.signalpath_id)
        created.append(
            ImportTrack(
                id=track_id,
                name=track_name,
                source_path=audio_file.path,
                role=audio_file.detected_role,
                route_role=route_role,
                signalpath_id=route.signalpath_id,
            )
        )

    verification = _verify_track_list(client)
    return BuildTracksResult(
        routes=routes,
        import_tracks=tuple(created),
        folders=(),
        verification=verification,
    )


def resolve_template_routes(client: PtClient, preset: TemplatePreset) -> dict[str, TemplateRoute]:
    """Resolve preset route roles from tracks already present in the template.

    A target may provide a direct `signalpath_id`, but the preferred path is a
    `reference_track`: MixPrep reads that existing template track's main output
    assignment and reuses the returned signal path for newly created import
    tracks.
    """
    raw_tracks = _read_track_list(client)
    by_name = {track.name: track for track in _track_index(raw_tracks).values()}
    reference_tracks = _template_reference_tracks(preset, by_name)
    assignments = _read_output_assignments(client, [track.id for track in reference_tracks])
    routes: dict[str, TemplateRoute] = {}

    for role, target in preset.track_build_specs.targets.items():
        if target.signalpath_id:
            routes[role] = TemplateRoute(
                role=role,
                folder_name=target.folder,
                signalpath_id=target.signalpath_id,
                output_name=target.folder,
                expected_format=target.format,
            )
            continue

        reference_name = target.reference_track or target.folder
        reference_track = by_name.get(reference_name)
        if reference_track is None:
            raise BuildTracksError(
                f"Template preset '{preset.key}' target '{role}' references missing "
                f"template track '{reference_name}'. Open the matching template session first."
            )

        assignment = assignments.get(reference_track.id) or assignments.get(reference_track.name)
        if assignment is None or not assignment.signalpath_id:
            raise BuildTracksError(
                f"Template preset '{preset.key}' target '{role}' could not resolve an output "
                f"signal path from reference track '{reference_name}'."
            )

        routes[role] = TemplateRoute(
            role=role,
            folder_name=target.folder,
            signalpath_id=assignment.signalpath_id,
            output_name=assignment.output_name or target.folder,
            expected_format=target.format,
        )
    return routes


def _template_reference_tracks(
    preset: TemplatePreset,
    by_name: Mapping[str, CreatedTrack],
) -> tuple[CreatedTrack, ...]:
    references: list[CreatedTrack] = []
    seen: set[str] = set()
    for role, target in preset.track_build_specs.targets.items():
        if target.signalpath_id:
            continue
        reference_name = target.reference_track or target.folder
        reference_track = by_name.get(reference_name)
        if reference_track is None:
            raise BuildTracksError(
                f"Template preset '{preset.key}' target '{role}' references missing "
                f"template track '{reference_name}'. Open the matching template session first."
            )
        if reference_track.id not in seen:
            seen.add(reference_track.id)
            references.append(reference_track)
    return tuple(references)


def _verify_track_list(client: PtClient) -> Mapping[str, Any]:
    response = client.call(
        "CId_GetTrackList",
        {
            "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
            "is_filter_list_additive": True,
            "pagination_request": {"limit": 0, "offset": 0},
        },
    )
    if not isinstance(response, Mapping):
        raise BuildTracksError("CId_GetTrackList returned an invalid response.")
    tracks = response.get("track_list", [])
    if not isinstance(tracks, list):
        raise BuildTracksError("CId_GetTrackList response did not include track_list.")
    return response


def _route_role_for_file(
    audio_file: ClassifiedAudioFile,
    targets: Mapping[str, TrackTargetSpec],
) -> str:
    role = audio_file.detected_role.strip().lower()
    target = audio_file.target_track.strip().lower().replace(" ", "_")
    candidates = (role, target)
    for candidate in candidates:
        if candidate in targets:
            return candidate
    if "vocal" in role or role in {"lead_vocal", "backing_vocal"}:
        return "vocals" if "vocals" in targets else role
    if "drum" in role:
        return "drums" if "drums" in targets else "drums_bed"
    if role in {"strings", "woodwinds", "brass", "percussion", "piano"} and role in targets:
        return role
    if role == "strings" and "orch_bed" in targets:
        return "orch_bed"
    if role in {"keys", "synth_keys", "synth_pad"} and "piano_bed" in targets:
        return "piano_bed"
    if role in {"synth_pad", "synth_fx", "rise_hit"} and "pad_bed" in targets:
        return "pad_bed"
    return "instruments" if "instruments" in targets else next(iter(targets))


def _coerce_audio_file(item: ClassifiedAudioFile | ImportTrackSpec) -> ClassifiedAudioFile:
    if isinstance(item, ClassifiedAudioFile):
        return item
    return ClassifiedAudioFile(
        path=item.source_path or Path(item.name),
        channel_count=item.channel_count,
        duration_seconds=None,
        detected_role=item.role,
        target_track=item.role,
        confidence="manual",
    )


def _import_track_name(audio_file: ClassifiedAudioFile) -> str:
    stem = audio_file.path.stem.strip() or "Audio"
    role = audio_file.detected_role.strip().lower().replace(" ", "_") or "audio"
    return f"MP_{role}_{stem}"[:120]


def _create_audio_track(client: PtClient, track_name: str, track_format: str) -> str:
    return _create_track(client, track_name, track_format, "TType_Audio")


def _create_track(client: PtClient, track_name: str, track_format: str, track_type: str) -> str:
    body = {
        "number_of_tracks": 1,
        "track_name": track_name,
        "track_format": track_format,
        "track_type": track_type,
        "track_timebase": "TTimebase_Samples",
        "insertion_point_position": "TIPoint_Last",
    }
    response = client.call("CId_CreateNewTracks", body)
    created_ids = response.get("created_track_ids", []) if isinstance(response, Mapping) else []
    if isinstance(created_ids, list) and created_ids:
        return str(created_ids[0])
    tracks = _track_index(_read_track_list(client))
    track = tracks.get(track_name)
    if track is None:
        raise BuildTracksError(f"Created track '{track_name}' was not returned by Pro Tools.")
    return track.id


def _read_track_list(client: PtClient) -> list[Mapping[str, Any]]:
    response = _verify_track_list(client)
    tracks = response.get("track_list", [])
    return [track for track in tracks if isinstance(track, Mapping)]


def _read_output_assignments(
    client: PtClient,
    track_ids: Sequence[str],
) -> dict[str, TrackOutputAssignment]:
    if not track_ids:
        return {}
    response = client.call("CId_GetTrackMainOutputAssignments", {"track_ids": list(track_ids)})
    return _assignment_index(response, track_ids)


def _assignment_index(response: Any, requested_track_ids: Sequence[str]) -> dict[str, TrackOutputAssignment]:
    assignments: dict[str, TrackOutputAssignment] = {}
    if not isinstance(response, Mapping):
        return assignments

    signalpath_ids = response.get("signalpath_ids")
    if isinstance(signalpath_ids, list):
        output_names = response.get("output_names")
        if not isinstance(output_names, list):
            output_names = []
        for index, track_id in enumerate(requested_track_ids):
            signalpath_id = _string_at(signalpath_ids, index)
            assignments[track_id] = TrackOutputAssignment(
                track_id=track_id,
                track_name=None,
                signalpath_id=signalpath_id,
                output_name=_string_at(output_names, index),
            )

    for assignment in _extract_assignment_records(response):
        track_id = _assignment_value(assignment, "track_id", "id", "trackId")
        track_name = _assignment_value(assignment, "track_name", "name", "trackName")
        signalpath_id = _assignment_value(
            assignment,
            "output_signalpath_id",
            "signalpath_id",
            "output_path_id",
            "id",
        )
        output_name = _assignment_value(
            assignment,
            "output_name",
            "signalpath_name",
            "output_path_name",
            "name",
        )
        resolved = TrackOutputAssignment(
            track_id=track_id,
            track_name=track_name,
            signalpath_id=signalpath_id,
            output_name=output_name,
        )
        if track_id:
            assignments[track_id] = resolved
        if track_name:
            assignments[track_name] = resolved
    return assignments


def _extract_assignment_records(response: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    for key in ("output_assignment_list", "track_output_assignments", "main_output_assignments", "assignments"):
        value = response.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, Mapping)]
    if "output_signalpath_id" in response or "signalpath_id" in response:
        return [response]
    return []


def _assignment_value(assignment: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = assignment.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value is not None and not isinstance(value, (list, dict)):
            text = str(value).strip()
            if text:
                return text
    return None


def _string_at(values: Sequence[Any], index: int) -> str | None:
    if index >= len(values):
        return None
    value = values[index]
    return value.strip() if isinstance(value, str) and value.strip() else None


def _track_index(raw_tracks: Sequence[Mapping[str, Any]]) -> dict[str, CreatedTrack]:
    tracks: dict[str, CreatedTrack] = {}
    for raw in raw_tracks:
        name = str(raw.get("name", "")).strip()
        track_id = _track_id(raw)
        if name and track_id:
            tracks[name] = CreatedTrack(
                id=track_id,
                name=name,
                type=str(raw.get("type")) if raw.get("type") is not None else "",
                format=str(raw.get("format")) if raw.get("format") is not None else "",
            )
    return tracks


def _track_id(raw: Mapping[str, Any]) -> str:
    return str(raw.get("id", "") or raw.get("id_compressed", "")).strip()


def _set_track_output(client: PtClient, track_id: str, signalpath_id: str) -> None:
    client.call(
        "CId_SetTrackMainOutputAssignments",
        {"track_ids": [track_id], "signalpath_ids": [signalpath_id]},
    )
