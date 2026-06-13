from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from mixprep.export_stems import (
    BounceRange,
    StemExportError,
    build_expected_files,
    define_stem_groups,
    export_filename,
    load_export_preset,
    plan_stem_export,
    validate_bounce_range,
    validate_session_routing,
)


class FakeClient:
    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, method: str, body: dict[str, Any] | None = None, **_: Any) -> Any:
        self.calls.append((method, body or {}))
        return self.responses.get(method, {})


def test_define_stem_groups_from_preset_configs() -> None:
    preset = load_export_preset("pop")

    groups = define_stem_groups(preset)

    drums = next(group for group in groups if group.key == "drums")
    assert drums.name == "Drums"
    assert drums.destination_track == "Drum"
    assert "KK_IN" in drums.tracks


def test_export_filename_uses_template_tokens() -> None:
    assert export_filename("My Song", "2026-05-21", "drum stem", 48000) == "My_Song_2026-05-21_drum_stem_48000.wav"


def test_build_expected_files_records_verification_plan(tmp_path: Path) -> None:
    drums = next(group for group in define_stem_groups(load_export_preset("pop")) if group.key == "drums")

    expected = build_expected_files(
        [drums],
        tmp_path,
        song="Song",
        sample_rate=48000,
        export_date=date(2026, 5, 21),
        duration_seconds=10.0,
    )

    assert expected[0].path == tmp_path / "Song_2026-05-21_drums_48000.wav"
    assert expected[0].channels == 2
    assert expected[0].duration_seconds == 10.0


def test_plan_stem_export_intersects_session_tracks(tmp_path: Path) -> None:
    client = FakeClient(
        {
            "CId_GetTrackList": {"track_list": [{"id": "1", "name": "OH"}, {"id": "2", "name": "LV"}]},
            "CId_GetSessionName": {"session_name": "My Song"},
            "CId_GetSessionSampleRate": {"sample_rate": "SR_48000"},
            "CId_GetSessionStartEnd": {"start": "00:00:00:00", "end": "00:03:00:00"},
        }
    )

    plan = plan_stem_export(client, load_export_preset("pop"), output_dir=tmp_path)

    drums = next(group for group in plan.stem_groups if group.key == "drums")
    vocals = next(group for group in plan.stem_groups if group.key == "vocals")
    assert drums.tracks == ("OH",)
    assert vocals.tracks == ("LV",)
    assert plan.song == "My_Song"
    assert plan.sample_rate == 48000
    assert plan.bounce_range.start == "00:00:00:00"


def test_validate_bounce_range_rejects_empty_or_zero_length_range() -> None:
    with pytest.raises(StemExportError, match="must differ"):
        validate_bounce_range(BounceRange("start", "start"))


def test_validate_session_routing_reports_mismatches() -> None:
    client = FakeClient(
        {
            "CId_GetTrackList": {"track_list": [{"id": "1", "name": "OH"}, {"id": "2", "name": "KK_IN"}]},
            "CId_GetTrackMainOutputAssignments": {
                "track_output_assignments": [
                    {"track_id": "1", "track_name": "OH", "output_signalpath_id": "0x300000a0", "output_name": "Drum"},
                    {"track_id": "2", "track_name": "KK_IN", "output_signalpath_id": "bad", "output_name": "VOC"},
                ]
            },
        }
    )

    result = validate_session_routing(client, load_export_preset("pop"))

    assert result["ok"] is False
    assert any(issue["track"] == "KK_IN" and issue["status"] == "mismatch" for issue in result["issues"])

