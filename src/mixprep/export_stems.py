"""Stem export planning and session validation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from mixprep.config import ConfigError
from mixprep.presets import MixPrepPreset, TrackTemplate, load_mixprep_preset
from mixprep.pt_sdk import PtClient, PtError


class StemExportError(PtError):
    """Raised when MixPrep cannot plan or validate a stem export."""


@dataclass(frozen=True)
class BounceRange:
    """Timeline range intended for a planned bounce."""

    start: str
    end: str
    source: str = "session"


@dataclass(frozen=True)
class StemGroup:
    """A planned stem group derived from a preset track template."""

    key: str
    name: str
    destination_track: str | None
    expected_format: str | None
    tracks: tuple[str, ...]

    @property
    def channel_count(self) -> int:
        return channels_for_format(self.expected_format)


@dataclass(frozen=True)
class StemExpectedFile:
    """A file expected after a dry-run or real stem export."""

    stem_group: str
    path: Path
    duration_seconds: float | None
    channels: int
    sample_rate: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "stem_group": self.stem_group,
            "path": str(self.path),
            "duration_seconds": self.duration_seconds,
            "channels": self.channels,
            "sample_rate": self.sample_rate,
        }


@dataclass(frozen=True)
class StemExportPlan:
    """Read-only plan for stem exports."""

    preset_key: str
    song: str
    sample_rate: int
    bounce_range: BounceRange
    stem_groups: tuple[StemGroup, ...]
    expected_files: tuple[StemExpectedFile, ...]
    dry_run: bool = True

    def report_dict(self) -> dict[str, Any]:
        return {
            "preset": self.preset_key,
            "song": self.song,
            "sample_rate": self.sample_rate,
            "dry_run": self.dry_run,
            "bounce_range": {
                "start": self.bounce_range.start,
                "end": self.bounce_range.end,
                "source": self.bounce_range.source,
            },
            "stem_groups": [
                {
                    "key": group.key,
                    "name": group.name,
                    "destination_track": group.destination_track,
                    "expected_format": group.expected_format,
                    "tracks": list(group.tracks),
                }
                for group in self.stem_groups
            ],
            "post_export_verification": [item.to_dict() for item in self.expected_files],
        }


@dataclass(frozen=True)
class RoutingValidationIssue:
    """One routing validation finding."""

    track: str
    expected: str
    actual: str | None
    status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track,
            "expected": self.expected,
            "actual": self.actual,
            "status": self.status,
        }


def load_export_preset(preset: str) -> MixPrepPreset:
    """Load a named stem/export preset."""
    key = preset.strip().lower()
    if key not in {"pop", "classical", "atmos"}:
        raise ConfigError(f"Unknown preset '{preset}'. Valid presets: atmos, classical, pop.")
    return load_mixprep_preset(Path("presets") / f"{key}.yaml")


def define_stem_groups(preset: MixPrepPreset) -> tuple[StemGroup, ...]:
    """Create stem groups directly from preset track templates."""
    return tuple(_group_from_template(key, template, template.tracks) for key, template in preset.track_templates.items())


def plan_stem_groups_from_session(client: PtClient, preset: MixPrepPreset) -> tuple[StemGroup, ...]:
    """Read session tracks and keep the preset tracks that are present."""
    session_tracks = {track_name(track) for track in read_session_tracks(client)}
    groups: list[StemGroup] = []
    for key, template in preset.track_templates.items():
        tracks = tuple(track for track in template.tracks if track in session_tracks)
        groups.append(_group_from_template(key, template, tracks))
    return tuple(groups)


def plan_stem_export(
    client: PtClient,
    preset: MixPrepPreset,
    *,
    output_dir: str | Path = ".",
    song: str | None = None,
    bounce_range: BounceRange | None = None,
    dry_run: bool = True,
) -> StemExportPlan:
    """Build a dry-run stem export plan from the active session."""
    groups = plan_stem_groups_from_session(client, preset)
    resolved_song = sanitize_token(song or read_session_name(client) or "session")
    sample_rate = read_session_sample_rate(client) or 48000
    resolved_range = validate_bounce_range(bounce_range or read_session_bounce_range(client))
    expected = build_expected_files(groups, output_dir, song=resolved_song, sample_rate=sample_rate)
    return StemExportPlan(
        preset_key=preset.key,
        song=resolved_song,
        sample_rate=sample_rate,
        bounce_range=resolved_range,
        stem_groups=groups,
        expected_files=expected,
        dry_run=dry_run,
    )


def build_expected_files(
    stem_groups: Sequence[StemGroup],
    output_dir: str | Path,
    *,
    song: str,
    sample_rate: int,
    export_date: date | None = None,
    duration_seconds: float | None = None,
) -> tuple[StemExpectedFile, ...]:
    """Create post-export verification expectations."""
    day = (export_date or date.today()).isoformat()
    base = Path(output_dir)
    expected: list[StemExpectedFile] = []
    for group in stem_groups:
        filename = export_filename(song, day, group.key, sample_rate)
        expected.append(
            StemExpectedFile(
                stem_group=group.key,
                path=base / filename,
                duration_seconds=duration_seconds,
                channels=group.channel_count,
                sample_rate=sample_rate,
            )
        )
    return tuple(expected)


def export_filename(song: str, export_date: str, stem_group: str, sample_rate: int) -> str:
    """Render `{song}_{date}_{stem_group}_{sr}.wav` safely."""
    return f"{sanitize_token(song)}_{export_date}_{sanitize_token(stem_group)}_{sample_rate}.wav"


def validate_bounce_range(bounce_range: BounceRange | None) -> BounceRange:
    """Validate or default the planned bounce range."""
    if bounce_range is None:
        return BounceRange(start="session_start", end="session_end", source="session")
    if not bounce_range.start or not bounce_range.end:
        raise StemExportError("Bounce range must include both start and end.")
    if bounce_range.start == bounce_range.end:
        raise StemExportError("Bounce range start and end must differ.")
    return bounce_range


def validate_session_routing(client: PtClient, preset: MixPrepPreset) -> dict[str, Any]:
    """Verify that known preset tracks route to expected preset destinations."""
    tracks = read_session_tracks(client)
    track_names = {track_name(track) for track in tracks}
    assignments = _assignment_index(client, tracks)
    issues: list[RoutingValidationIssue] = []

    for route in preset.signal_paths.values():
        expected = route.destination_track or route.signalpath_id
        for name in route.tracks:
            if name not in track_names:
                issues.append(RoutingValidationIssue(name, expected, None, "missing_track"))
                continue
            actual = assignments.get(name)
            status = "ok" if _matches_expected_route(route.destination_track, route.signalpath_id, actual) else "mismatch"
            issues.append(RoutingValidationIssue(name, expected, actual, status))

    return {
        "preset": preset.key,
        "ok": all(issue.status == "ok" for issue in issues),
        "tracks_checked": len(issues),
        "issues": [issue.to_dict() for issue in issues if issue.status != "ok"],
    }


def read_session_tracks(client: PtClient) -> list[Mapping[str, Any]]:
    """Read all tracks from the active session."""
    response = client.call(
        "CId_GetTrackList",
        {
            "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
            "is_filter_list_additive": True,
            "pagination_request": {"limit": 0, "offset": 0},
        },
    )
    tracks = response.get("track_list", []) if isinstance(response, Mapping) else []
    if not isinstance(tracks, list):
        raise StemExportError("CId_GetTrackList returned an invalid track_list.")
    return [track for track in tracks if isinstance(track, Mapping)]


def read_session_name(client: PtClient) -> str | None:
    response = _optional_call(client, "CId_GetSessionName", {})
    if isinstance(response, Mapping):
        value = response.get("session_name") or response.get("name")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def read_session_sample_rate(client: PtClient) -> int | None:
    response = _optional_call(client, "CId_GetSessionSampleRate", {})
    if isinstance(response, Mapping):
        value = response.get("sample_rate") or response.get("current_setting")
        return parse_sample_rate(value)
    return None


def read_session_bounce_range(client: PtClient) -> BounceRange:
    response = _optional_call(client, "CId_GetSessionStartEnd", {})
    if isinstance(response, Mapping):
        start = response.get("start") or response.get("session_start") or "session_start"
        end = response.get("end") or response.get("session_end") or "session_end"
        return BounceRange(start=str(start), end=str(end), source="session")
    return BounceRange(start="session_start", end="session_end", source="session")


def track_name(track: Mapping[str, Any]) -> str:
    value = track.get("name")
    return value.strip() if isinstance(value, str) else ""


def channels_for_format(track_format: str | None) -> int:
    if not track_format:
        return 2
    normalized = track_format.removeprefix("TFormat_").replace("_", ".")
    formats = {
        "Mono": 1,
        "Stereo": 2,
        "LCR": 3,
        "Quad": 4,
        "5.0": 5,
        "5.1": 6,
        "7.1": 8,
        "7.1.2": 10,
        "7.1.4": 12,
    }
    return formats.get(normalized, 2)


def parse_sample_rate(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        digits = "".join(char for char in value if char.isdigit())
        if digits:
            return int(digits)
    return None


def sanitize_token(value: str) -> str:
    cleaned = value.strip().replace(" ", "_")
    return "".join(char for char in cleaned if char.isalnum() or char in {"_", "-"}).strip("_") or "session"


def _group_from_template(key: str, template: TrackTemplate, tracks: Sequence[str]) -> StemGroup:
    return StemGroup(
        key=key,
        name=key.replace("_", " ").title(),
        destination_track=template.destination_track,
        expected_format=template.expected_format,
        tracks=tuple(tracks),
    )


def _assignment_index(client: PtClient, tracks: Sequence[Mapping[str, Any]]) -> dict[str, str | None]:
    assignments: dict[str, str | None] = {}
    for track in tracks:
        name = track_name(track)
        track_id = str(track.get("id") or track.get("id_compressed") or "")
        if not track_id:
            assignments.setdefault(name, None)
            continue
        response = _optional_call(client, "CId_GetTrackMainOutputAssignments", {"track_ids": [track_id]})
        for assignment in _extract_assignments(response):
            output_name = _assignment_value(assignment, "output_name", "signalpath_name", "name")
            signalpath_id = _assignment_value(assignment, "output_signalpath_id", "signalpath_id", "id")
            actual = output_name or signalpath_id
            assigned_track_id = _assignment_value(assignment, "track_id", "id") or track_id
            assigned_name = _assignment_value(assignment, "track_name", "name") or name
            if assigned_track_id:
                assignments[assigned_track_id] = actual
            if assigned_name:
                assignments[assigned_name] = actual
        assignments.setdefault(name, assignments.get(track_id))
    return assignments


def _extract_assignments(response: Any) -> list[Mapping[str, Any]]:
    if not isinstance(response, Mapping):
        return []
    for key in ("output_assignment_list", "track_output_assignments", "main_output_assignments", "assignments"):
        value = response.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, Mapping)]
    return [response] if "output_signalpath_id" in response else []


def _assignment_value(assignment: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = assignment.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    output = assignment.get("output")
    if isinstance(output, Mapping):
        for key in keys:
            value = output.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _matches_expected_route(destination_track: str | None, signalpath_id: str, actual: str | None) -> bool:
    if actual is None:
        return False
    if destination_track and destination_track.casefold() in actual.casefold():
        return True
    return signalpath_id.casefold() == actual.casefold()


def _optional_call(client: PtClient, method: str, body: Mapping[str, Any]) -> Any:
    try:
        return client.call(method, dict(body))
    except PtError:
        return None
