from __future__ import annotations

import pytest

from mixprep.template_analysis import analyze_template_index
from mixprep.template_index import TemplateIndexError


def test_analyze_template_index_builds_generic_graph() -> None:
    analysis = analyze_template_index(
        {
            "label": "custom",
            "tracks": [
                {
                    "name": "Music",
                    "type": "TType_RoutingFolder",
                    "format": "TFormat_Stereo",
                    "main_output_signalpath_id": "sp-master",
                    "main_output": "Master",
                    "ui_folder_state": "open",
                    "role": "routing_folder_receiver",
                },
                {
                    "name": "GTR 1",
                    "type": "TType_Audio",
                    "format": "TFormat_Mono",
                    "parent_folder_name": "Music",
                    "main_output_signalpath_id": "sp-master",
                    "main_output": "Master",
                    "contains_clips": False,
                    "role": "audio_clip_slot",
                },
                {
                    "name": "Vocal Stem",
                    "type": "TType_Aux",
                    "format": "TFormat_Stereo",
                    "main_output_signalpath_id": "sp-out",
                    "main_output": "Output L/R",
                },
            ],
            "ui_merge": {
                "ui_coverage_complete": True,
                "matched_tracks": ["Music", "GTR 1", "Vocal Stem"],
                "missing_ui_tracks": [],
                "closed_folders": [],
            },
        }
    )

    assert analysis["label"] == "custom"
    assert analysis["analysis_type"] == "generic_template_graph"
    assert analysis["summary"]["track_count"] == 3
    assert analysis["summary"]["signalpath_group_count"] == 2
    assert analysis["folder_tree"]["folders"]["Music"]["children"] == ["GTR 1"]
    assert analysis["role_groups"]["audio_clip_slot"] == ["GTR 1"]
    assert analysis["ui_coverage"]["complete"] is True
    assert analysis["summary"]["confidence"]["level"] == "high"
    stem_candidates = analysis["candidates"]["stem_bus_candidates"]
    assert {item["signalpath_id"] for item in stem_candidates} == {"sp-master", "sp-out"}


def test_analyze_template_index_reports_ui_and_closed_folder_risks() -> None:
    analysis = analyze_template_index(
        {
            "tracks": [
                {
                    "name": "Strings",
                    "type": "TType_RoutingFolder",
                    "format": "TFormat_7_1_2",
                    "ui_folder_state": "closed",
                    "main_output_signalpath_id": "sp-bed",
                },
                {
                    "name": "Violin 1",
                    "type": "TType_Audio",
                    "format": "TFormat_Mono",
                    "parent_folder_name": "Strings",
                },
            ],
            "ui_merge": {
                "ui_coverage_complete": False,
                "matched_tracks": ["Strings"],
                "missing_ui_tracks": ["Violin 1"],
                "closed_folders": ["Strings"],
            },
        }
    )

    codes = {risk["code"] for risk in analysis["risks"]}
    assert "missing_output_signalpath" in codes
    assert "ui_coverage_incomplete" in codes
    assert "closed_folders_in_ui_capture" in codes
    assert analysis["ui_coverage"]["missing_tracks"] == ["Violin 1"]
    assert analysis["summary"]["confidence"]["level"] == "low"


def test_analyze_template_index_derives_missing_ui_tracks_from_track_status() -> None:
    analysis = analyze_template_index(
        {
            "tracks": [
                {"name": "Seen", "type": "TType_Aux", "ui_capture_status": "matched"},
                {"name": "Hidden", "type": "TType_Audio", "ui_capture_status": "missing_from_ui_capture"},
            ],
            "ui_merge": {
                "matched_tracks": ["Seen"],
            },
        }
    )

    assert analysis["ui_coverage"]["missing_tracks"] == ["Hidden"]
    assert analysis["ui_coverage"]["missing_track_count"] == 1
    assert analysis["ui_coverage"]["complete"] is False


def test_analyze_template_index_derives_missing_ui_tracks_from_matched_list() -> None:
    analysis = analyze_template_index(
        {
            "tracks": [
                {"name": "Seen", "type": "TType_Aux"},
                {"name": "Hidden", "type": "TType_Audio"},
            ],
            "ui_merge": {
                "ui_coverage_complete": False,
                "matched_tracks": ["Seen"],
            },
        }
    )

    assert analysis["ui_coverage"]["missing_tracks"] == ["Hidden"]


def test_analyze_template_index_requires_tracks() -> None:
    with pytest.raises(TemplateIndexError, match="tracks"):
        analyze_template_index({})
