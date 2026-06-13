from __future__ import annotations

import json
from pathlib import Path

import pytest

from mixprep.template_index import (
    TemplateIndexError,
    load_json_mapping,
    merge_template_index_with_ui,
    read_current_template_index,
    write_json_mapping,
)


class FakeTemplateIndexClient:
    def call(self, method: str, body: dict | None = None, **kwargs):
        if method == "CId_GetSessionName":
            return {"session_name": "atmos"}
        if method == "CId_GetTrackList":
            return {
                "track_list": [
                    {
                        "id": "bed",
                        "name": "Drum_Bed",
                        "type": "TType_RoutingFolder",
                        "format": "TFormat_7_1_2",
                    },
                    {"id": "kick", "name": "Kick", "type": "TType_Audio", "format": "TFormat_Mono"},
                    {"id": "db1", "name": "DB 1", "type": "TType_Audio", "format": "TFormat_Mono"},
                    {"id": "folder", "name": "Bass", "type": "TType_BasicFolder", "format": "TFormat_None"},
                ]
            }
        if method == "CId_GetTrackMainOutputAssignments":
            track_id = body["track_ids"][0]
            if track_id == "db1":
                return {"signalpath_ids": [None]}
            return {"signalpath_ids": ["sp-bed"], "output_names": ["Bed 1-10"]}
        return {}


def test_read_current_template_index_builds_summary_and_roles() -> None:
    index = read_current_template_index(FakeTemplateIndexClient(), label="atmos")

    assert index["session"] == {"session_name": "atmos"}
    assert index["summary"]["track_count"] == 4
    assert index["summary"]["by_type"]["TType_RoutingFolder"] == 1
    assert index["summary"]["by_format"]["TFormat_7_1_2"] == 1
    assert index["tracks"][0]["channel_count"] == 10
    assert index["tracks"][0]["role"] == "routing_folder_receiver"
    assert index["tracks"][1]["role"] == "audio_clip_slot"
    assert index["tracks"][2]["main_output_signalpath_id"] is None
    assert index["tracks"][3]["output_read_status"] == "skipped_unsupported_track_type"


def test_merge_template_index_with_ui_adds_ui_fields_without_overwriting_ptsl() -> None:
    template_index = {
        "label": "atmos",
        "ptsl_capabilities": {"main_output": "ptsl"},
        "tracks": [
            {
                "name": "Vocal_Room",
                "main_output": None,
                "main_output_signalpath_id": "0x3000020a",
            },
            {"name": "Drum_Bed", "main_output_signalpath_id": "0x3000020a"},
        ],
    }
    ui_capture = {
        "capture_type": "visible_ui_observation",
        "source": "test",
        "observations": [
            {
                "track": "Vocal_Room",
                "ui_main_input": "no input",
                "ui_main_output_raw": "Bed 1-10",
                "ui_object_assignment_raw": "no object",
                "object_classification": "renderer_bed_route",
            },
            {"track": "Not In Template", "ui_object_assignment_raw": "no object"},
        ],
    }

    merged = merge_template_index_with_ui(template_index, ui_capture)

    vocal_room = merged["tracks"][0]
    assert vocal_room["main_output_signalpath_id"] == "0x3000020a"
    assert vocal_room["ui_main_input"] == "no input"
    assert vocal_room["ui_main_output"] == "Bed 1-10"
    assert vocal_room["ui_object_assignment"] == "no object"
    assert vocal_room["object_classification"] == "renderer_bed_route"
    assert merged["ui_merge"]["matched_tracks"] == ["Vocal_Room"]
    assert merged["ui_merge"]["unmatched_ui_tracks"] == ["Not In Template"]
    assert merged["ui_merge"]["missing_ui_tracks"] == ["Drum_Bed"]
    assert merged["ui_merge"]["ui_coverage_complete"] is False
    assert merged["tracks"][1]["ui_capture_status"] == "missing_from_ui_capture"
    assert merged["tracks"][1]["ui_object_assignment_confidence"] == "missing_from_ui_capture"
    assert merged["ptsl_capabilities"]["main_output"] == "ptsl"
    assert "ui_object_assignment" in merged["ptsl_capabilities"]


def test_merge_template_index_records_closed_folders_from_ui() -> None:
    merged = merge_template_index_with_ui(
        {"tracks": [{"name": "Strings_Bed"}, {"name": "Violin 1"}]},
        {
            "observations": [
                {
                    "track": "Strings_Bed",
                    "ui_folder_state": "closed",
                    "ui_track_type": "TType_RoutingFolder",
                },
            ]
        },
    )

    assert merged["tracks"][0]["ui_folder_state"] == "closed"
    assert merged["ui_merge"]["closed_folders"] == ["Strings_Bed"]
    assert merged["ui_merge"]["missing_ui_tracks"] == ["Violin 1"]


def test_merge_template_index_with_ui_counts_renderer_object_candidates() -> None:
    merged = merge_template_index_with_ui(
        {"tracks": [{"name": "FX Object"}]},
        {
            "observations": [
                {
                    "track": "FX Object",
                    "ui_object_assignment_raw": "Object 12",
                    "object_classification": "renderer_object_candidate",
                }
            ]
        },
    )

    assert merged["ui_merge"]["renderer_object_candidates"] == ["FX Object"]
    assert merged["tracks"][0]["ui_object_assignment"] == "Object 12"


def test_merge_template_index_accepts_object_column_observations_shape() -> None:
    merged = merge_template_index_with_ui(
        {"tracks": [{"name": "Vocal_Room"}]},
        {
            "object_column_observations": [
                {
                    "track": "Vocal_Room",
                    "ui_main_output": "Bed 1-10",
                    "ui_object_assignment": "no object",
                }
            ]
        },
    )

    assert merged["ui_merge"]["matched_tracks"] == ["Vocal_Room"]
    assert merged["tracks"][0]["ui_main_output"] == "Bed 1-10"
    assert merged["tracks"][0]["object_classification"] == "renderer_bed_route"


def test_merge_template_index_skips_not_template_evidence() -> None:
    merged = merge_template_index_with_ui(
        {"tracks": [{"name": "MP_test"}, {"name": "Vocal_Room"}]},
        {
            "observations": [
                {
                    "track": "MP_test",
                    "ui_object_assignment_raw": "no object",
                    "classification": "not_template_evidence",
                },
                {"track": "Vocal_Room", "ui_object_assignment_raw": "no object"},
            ]
        },
    )

    assert merged["ui_merge"]["matched_tracks"] == ["Vocal_Room"]
    assert merged["ui_merge"]["skipped_not_template_evidence_tracks"] == ["MP_test"]
    assert "ui_object_assignment" not in merged["tracks"][0]


def test_merge_template_index_rejects_invalid_inputs() -> None:
    with pytest.raises(TemplateIndexError, match="tracks"):
        merge_template_index_with_ui({}, {"observations": []})
    with pytest.raises(TemplateIndexError, match="observations"):
        merge_template_index_with_ui({"tracks": []}, {})


def test_json_helpers_round_trip(tmp_path: Path) -> None:
    output = tmp_path / "merged.json"

    write_json_mapping({"hello": "世界"}, output)

    assert json.loads(output.read_text(encoding="utf-8")) == {"hello": "世界"}
    assert load_json_mapping(output) == {"hello": "世界"}


def test_load_json_mapping_rejects_non_object(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("[]", encoding="utf-8")

    with pytest.raises(TemplateIndexError, match="object"):
        load_json_mapping(path)
