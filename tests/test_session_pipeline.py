from __future__ import annotations

from pathlib import Path
from typing import Any

from mixprep.classify_files import ClassifiedAudioFile
from mixprep.session_pipeline import build_session_from_preset
from mixprep.template_presets import FolderBuildSpec, TemplatePreset, TrackBuildSpecs, TrackTargetSpec


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.created = 0

    def call(self, method: str, body: dict[str, Any] | None = None, *, require_session: bool = True) -> Any:
        self.calls.append((method, body or {}))
        if method == "CId_CreateNewTracks":
            self.created += 1
            return {"created_track_ids": [f"track-{self.created}"]}
        if method == "CId_GetTrackList":
            return {"track_list": [{"id": "ref-1", "name": "OH"}, {"id": "track-1", "name": "MP_drums_Kick"}]}
        if method == "CId_GetTrackMainOutputAssignments":
            return {
                "track_output_assignments": [
                    {
                        "track_id": "ref-1",
                        "track_name": "OH",
                        "output_signalpath_id": "sp-drum",
                        "output_name": "Drum",
                    }
                ]
            }
        return {}


def test_build_session_from_preset_resolves_template_routes_without_opening_session() -> None:
    client = FakeClient()
    audio = ClassifiedAudioFile(Path("Kick.wav"), 1, 1.0, "drums", "Drum", "exact")

    result = build_session_from_preset(client, _preset(), [audio])

    assert result.preset_key == "custom"
    assert result.track_count == 1
    assert len(result.folder_tracks) == 0
    assert len(result.import_tracks) == 1
    methods = [call[0] for call in client.calls]
    assert "CId_CreateNewTracks" in methods
    assert "CId_SetTrackMainOutputAssignments" in methods
    assert "CId_OpenSession" not in methods
    assert "CId_CreateSession" not in methods
    assert "CId_Import" not in methods


def _preset() -> TemplatePreset:
    return TemplatePreset(
        key="custom",
        display_name="Custom",
        template_path=Path("template.ptx"),
        template_file="template.ptx",
        template_group="MixPrep",
        template_name="Custom Template",
        open_mode="create_from_template",
        track_build_specs=TrackBuildSpecs(
            folders=(FolderBuildSpec("Drum_Bus", "TFormat_Stereo"),),
            targets={"drums": TrackTargetSpec("drums", "Drum", "TFormat_Stereo", reference_track="OH")},
        ),
    )
