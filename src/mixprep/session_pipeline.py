"""Preset-backed Pro Tools session build pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from mixprep.build_tracks import BuildTracksResult, CreatedTrack, ImportTrack, build_import_tracks
from mixprep.classify_files import ClassifiedAudioFile
from mixprep.pt_sdk import PtClient, PtError
from mixprep.template_presets import TemplatePreset


class SessionPipelineError(PtError):
    """Raised when preset session build or validation fails."""


@dataclass(frozen=True)
class SessionBuildResult:
    """Result of building preset-defined tracks in the active session."""

    preset_key: str
    display_name: str
    folder_tracks: tuple[CreatedTrack, ...]
    import_tracks: tuple[ImportTrack, ...]
    routes: Mapping[str, Any]
    verification: Mapping[str, Any] | None = None

    @property
    def track_count(self) -> int:
        """Number of tracks MixPrep created in this build step."""
        return len(self.folder_tracks) + len(self.import_tracks)

    @property
    def tracks(self) -> tuple[CreatedTrack | ImportTrack, ...]:
        """All tracks created by MixPrep."""
        return (*self.folder_tracks, *self.import_tracks)


def build_session_from_preset(
    client: PtClient,
    preset: TemplatePreset,
    audio_files: Sequence[ClassifiedAudioFile],
) -> SessionBuildResult:
    """Create routing folders, audio import tracks, and route them from preset specs."""
    try:
        result: BuildTracksResult = build_import_tracks(client, preset, audio_files)
    except PtError:
        raise
    except Exception as exc:
        raise SessionPipelineError(f"Could not build session from preset '{preset.key}': {exc}") from exc

    return SessionBuildResult(
        preset_key=preset.key,
        display_name=preset.display_name,
        folder_tracks=result.folders,
        import_tracks=result.import_tracks,
        routes=result.routes,
        verification=result.verification,
    )


def read_track_list(client: PtClient) -> list[Mapping[str, Any]]:
    """Read all tracks from the active Pro Tools session."""
    response = client.call(
        "CId_GetTrackList",
        {
            "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
            "is_filter_list_additive": True,
            "pagination_request": {"limit": 0, "offset": 0},
        },
    )
    if not isinstance(response, Mapping):
        raise SessionPipelineError("CId_GetTrackList returned an invalid response.")
    tracks = response.get("track_list", [])
    if not isinstance(tracks, list):
        raise SessionPipelineError("CId_GetTrackList response did not include track_list.")
    return [track for track in tracks if isinstance(track, Mapping)]
