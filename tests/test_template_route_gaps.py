from __future__ import annotations

from mixprep.template_route_gaps import unresolved_route_gaps


def test_unresolved_route_gaps_reports_ui_resolution_items() -> None:
    report = unresolved_route_gaps(
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "Piano.L.wav",
                    "create_track_name": "Piano_L",
                    "route_reference_track_name": "Piano",
                    "route_signalpath_id": None,
                    "route_signalpath_source": "unresolved_receiver_input",
                    "warnings": ["receiver_has_no_captured_output"],
                },
                {
                    "action": "create_audio_track",
                    "source_path": "Fl1.wav",
                    "create_track_name": "Fl1",
                    "route_reference_track_name": "WW_Frist",
                    "route_signalpath_id": "sp-ww-main",
                    "route_signalpath_source": "child_main_receiver_output",
                },
            ]
        }
    )

    assert report["summary"]["unresolved_route_count"] == 1
    gap = report["unresolved_routes"][0]
    assert gap["create_track_name"] == "Piano_L"
    assert gap["route_reference_track_name"] == "Piano"
    assert "feeding Piano" in gap["ui_resolution_hint"]
