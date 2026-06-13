from __future__ import annotations

from pathlib import Path
from typing import Any

from mixprep.build_tracks import build_import_tracks
from mixprep.classify_files import ClassifiedAudioFile
from mixprep.template_presets import FolderBuildSpec, TemplatePreset, TrackBuildSpecs, TrackTargetSpec


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.created = 0
        self.template_tracks = [
            {"id": "ref-1", "name": "OH"},
            {"id": "ref-2", "name": "LV"},
        ]

    def call(self, method: str, body: dict[str, Any] | None = None, **_: Any) -> Any:
        self.calls.append((method, body or {}))
        if method == "CId_CreateNewTracks":
            self.created += 1
            return {"created_track_ids": [f"track-{self.created}"]}
        if method == "CId_GetTrackList":
            created = [{"id": f"track-{index}", "name": f"Track {index}"} for index in range(1, self.created + 1)]
            return {"track_list": [*self.template_tracks, *created]}
        if method == "CId_GetTrackMainOutputAssignments":
            return {
                "track_output_assignments": [
                    {
                        "track_id": "ref-1",
                        "track_name": "OH",
                        "output_signalpath_id": "sp-drum",
                        "output_name": "Drum",
                    },
                    {
                        "track_id": "ref-2",
                        "track_name": "LV",
                        "output_signalpath_id": "sp-vocals",
                        "output_name": "VOC",
                    },
                ]
            }
        return {}


def test_build_import_tracks_resolves_template_routes_and_creates_audio_only() -> None:
    client = FakeClient()
    audio = ClassifiedAudioFile(Path("Kick.wav"), 1, 1.0, "drums", "Drum", "exact")

    result = build_import_tracks(client, _preset(), [audio])

    assert result.folders == ()
    assert result.routes["drums"].signalpath_id == "sp-drum"
    assert result.import_tracks[0].id == "track-1"
    create_calls = [call for call in client.calls if call[0] == "CId_CreateNewTracks"]
    assert [call[1]["track_type"] for call in create_calls] == ["TType_Audio"]
    assert create_calls[0][1]["track_format"] == "TFormat_Stereo"
    set_calls = [call for call in client.calls if call[0] == "CId_SetTrackMainOutputAssignments"]
    assert set_calls == [("CId_SetTrackMainOutputAssignments", {"track_ids": ["track-1"], "signalpath_ids": ["sp-drum"]})]


def test_build_import_tracks_maps_vocal_to_vocals_target() -> None:
    client = FakeClient()
    audio = ClassifiedAudioFile(Path("LV.wav"), 1, 1.0, "lead_vocal", "Lead Vocal", "exact")

    result = build_import_tracks(client, _preset(), [audio])

    assert result.import_tracks[0].route_role == "vocals"
    assert result.import_tracks[0].signalpath_id == "sp-vocals"


def _preset() -> TemplatePreset:
    return TemplatePreset(
        key="pop",
        display_name="Pop",
        template_path=Path("pop.ptx"),
        template_file="pop.ptx",
        template_group=None,
        template_name=None,
        open_mode="create_from_template",
        track_build_specs=TrackBuildSpecs(
            folders=(
                FolderBuildSpec("Mastering_Bus", "TFormat_Stereo"),
                FolderBuildSpec("Drum_Bus", "TFormat_Stereo", "Mastering_Bus"),
            ),
            targets={
                "drums": TrackTargetSpec("drums", "Drum", "TFormat_Stereo", reference_track="OH"),
                "vocals": TrackTargetSpec("vocals", "VOC", "TFormat_Stereo", reference_track="LV"),
            },
        ),
    )
