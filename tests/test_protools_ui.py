from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from mixprep.protools_ui import (
    ProToolsUICaptureError,
    apply_swift_ax_output_assignments,
    apply_swift_ax_pan_assignments,
    capture_accessibility_pages,
    capture_accessibility_dump,
    capture_swift_ax_dump,
    crawl_ui_pages,
    combine_ui_captures,
    import_session_data_via_accessibility,
    parse_ui_dump,
    ui_capture_coverage,
)


def test_parse_ui_dump_extracts_bed_and_object_fields() -> None:
    capture = parse_ui_dump(
        """
        OBJECT
        container Vocal_Room - Aux Track
        no input ID: inpt
        Bed 1-10 ID: opna
        no object
        """,
        label="atmos",
    )

    assert capture["label"] == "atmos"
    assert capture["scope"]["object_column_seen"] is True
    assert capture["observations"][0]["track"] == "Vocal_Room"
    assert capture["observations"][0]["ui_track_type"] == "TType_Aux"
    assert capture["observations"][0]["ui_main_input"] == "no input"
    assert capture["observations"][0]["ui_main_output_raw"] == "Bed 1-10"
    assert capture["observations"][0]["ui_object_assignment_raw"] == "no object"
    assert capture["observations"][0]["object_classification"] == "renderer_bed_route"


def test_parse_ui_dump_marks_non_no_object_as_candidate() -> None:
    capture = parse_ui_dump(
        """
        OBJECT
        row FX_Object - Audio Track
        no input ID: inpt
        Output L/R ID: opna
        Object 12
        """,
        label="atmos",
    )

    observation = capture["observations"][0]
    assert observation["ui_main_output_raw"] == "Output L/R"
    assert observation["ui_object_assignment_raw"] == "Object 12"
    assert observation["object_classification"] == "renderer_object_candidate"


def test_parse_ui_dump_accepts_generic_accessibility_lines() -> None:
    capture = parse_ui_dump(
        '''
        role="AXStaticText" name="OBJECT"
        role="AXGroup" name="FX_Object - Audio Track"
        role="AXPopUpButton" name="no input" id="inpt"
        role="AXPopUpButton" name="Bed 1-10" id="opna"
        role="AXStaticText" name="Object 12"
        ''',
        label="atmos",
    )

    observation = capture["observations"][0]
    assert observation["track"] == "FX_Object"
    assert observation["ui_track_type"] == "TType_Audio"
    assert observation["ui_main_input"] == "no input"
    assert observation["ui_main_output_raw"] == "Bed 1-10"
    assert observation["ui_object_assignment_raw"] == "Object 12"
    assert observation["object_classification"] == "renderer_object_candidate"


def test_parse_ui_dump_normalizes_folder_state_and_object_id() -> None:
    capture = parse_ui_dump(
        """
        OBJECT
        container Closed. Strings_Bed - Routing Folder Track
        no input ID: inpt
        Bed 1-10 ID: opna
        Object 12 ID: obna
        """,
        label="atmos",
    )

    observation = capture["observations"][0]
    assert observation["track"] == "Strings_Bed"
    assert observation["ui_folder_state"] == "closed"
    assert observation["ui_object_assignment_raw"] == "Object 12"
    assert observation["object_classification"] == "renderer_object_candidate"


def test_parse_ui_dump_accepts_computer_use_track_list_rows() -> None:
    capture = parse_ui_dump(
        """
        80 button Open. Drum_Bed - Routing Folder Track , ID: 1399343204:ELEM:1:0
        175 button Selected. Closed. Strings_Bed - Routing Folder Track , ID: 1399343204:ELEM:1:19
        385 button Vocal_Room - Aux Track , ID: 1399343204:ELEM:1:61
        """,
        label="atmos",
    )

    by_track = {item["track"]: item for item in capture["observations"]}
    assert by_track["Drum_Bed"]["ui_folder_state"] == "open"
    assert by_track["Strings_Bed"]["ui_folder_state"] == "closed"
    assert by_track["Vocal_Room"]["ui_track_type"] == "TType_Aux"


def test_combine_ui_captures_dedupes_by_last_page() -> None:
    first = {
        "scope": {"object_column_seen": True},
        "observations": [
            {"track": "Vocal_Room", "ui_main_output_raw": "Bed 1-7"},
            {"track": "EGTA_Delay", "ui_main_output_raw": "Bed 1-10"},
        ],
    }
    second = {
        "scope": {"object_column_seen": True},
        "observations": [{"track": "Vocal_Room", "ui_main_output_raw": "Bed 1-10"}],
    }

    combined = combine_ui_captures([first, second], label="atmos")

    assert combined["scope"]["page_count"] == 2
    assert combined["scope"]["raw_observation_count"] == 3
    assert combined["scope"]["deduped_observation_count"] == 2
    by_track = {item["track"]: item for item in combined["observations"]}
    assert by_track["Vocal_Room"]["ui_main_output_raw"] == "Bed 1-10"
    assert by_track["Vocal_Room"]["ui_capture_page"] == 2


def test_capture_accessibility_dump_invokes_osascript(monkeypatch) -> None:
    calls = {}

    def fake_run(args, **kwargs):
        calls["args"] = args
        calls["input"] = kwargs["input"]
        return SimpleNamespace(returncode=0, stdout='role="AXWindow" name="Edit: atmos"\n', stderr="")

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    text = capture_accessibility_dump(process_name="Pro Tools", window_name="Edit", max_depth=3)

    assert text == 'role="AXWindow" name="Edit: atmos"\n'
    assert calls["args"] == ["osascript"]
    assert 'set targetWindow to my findWindow("Pro Tools", "Edit")' in calls["input"]
    assert "depth < maxDepth" in calls["input"]


def test_capture_accessibility_dump_supports_track_header_scope(monkeypatch) -> None:
    calls = {}

    def fake_run(args, **kwargs):
        calls["input"] = kwargs["input"]
        return SimpleNamespace(returncode=0, stdout="OBJECT\n", stderr="")

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    text = capture_accessibility_dump(scope="track-headers", window_name="Edit")

    assert text == "OBJECT\n"
    assert 'my firstChildValueWithId(childElement, "opna")' in calls["input"]
    assert 'my firstChildValueWithId(childElement, "obna")' in calls["input"]
    assert "__MAX_DEPTH__" not in calls["input"]


def test_capture_accessibility_dump_reports_accessibility_denial(monkeypatch) -> None:
    def fake_run(args, **kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="execution error: osascript is not allowed assistive access. (-1728)",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    with pytest.raises(ProToolsUICaptureError, match="Accessibility denied"):
        capture_accessibility_dump()


def test_import_session_data_pastes_full_template_path_in_open_panel(tmp_path: Path, monkeypatch) -> None:
    template = tmp_path / "pop.ptx"
    template.write_bytes(b"placeholder")
    scripts: list[str] = []

    def fake_run(args, **kwargs):
        scripts.append("\n".join(args))
        return SimpleNamespace(returncode=0, stdout="ok\n", stderr="")

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    result = import_session_data_via_accessibility(template, timeout_seconds=2)

    combined = "\n".join(scripts)
    assert result["status"] == "imported"
    assert f'set the clipboard to "{template}"' in combined
    assert 'keystroke "v" using {command down}' in combined
    assert 'perform action "AXPress" of button "Open"' in combined
    assert "mpOpenFileNamed" not in combined


def test_ui_capture_coverage_compares_expected_tracks() -> None:
    coverage = ui_capture_coverage(
        {"observations": [{"track": "A"}, {"track": "B"}, {"track": "Extra"}]},
        expected_tracks=["A", "B", "C"],
    )

    assert coverage["matched_expected_track_count"] == 2
    assert coverage["missing_expected_tracks"] == ["C"]
    assert coverage["extra_captured_tracks"] == ["Extra"]
    assert coverage["complete"] is False


def test_crawl_ui_pages_stops_when_expected_tracks_complete() -> None:
    pages = {
        1: "OBJECT\ncontainer A - Aux Track\nno object ID: obna\n",
        2: "OBJECT\ncontainer B - Aux Track\nno object ID: obna\n",
    }
    scrolled = []

    capture = crawl_ui_pages(
        label="custom",
        expected_tracks=["A", "B"],
        max_pages=5,
        capture_page=lambda page: pages[page],
        scroll_page=lambda page: scrolled.append(page),
    )

    assert capture["scope"]["stop_reason"] == "expected_tracks_complete"
    assert capture["coverage"]["complete"] is True
    assert capture["coverage"]["captured_track_count"] == 2
    assert scrolled == [1]


def test_crawl_ui_pages_stops_after_stale_pages() -> None:
    capture = crawl_ui_pages(
        expected_tracks=["A", "B"],
        max_pages=4,
        stop_after_stale_pages=2,
        capture_page=lambda page: "OBJECT\ncontainer A - Aux Track\nno object ID: obna\n",
        scroll_page=lambda page: None,
    )

    assert capture["scope"]["stop_reason"] == "stale_pages"
    assert capture["coverage"]["missing_expected_tracks"] == ["B"]
    assert capture["crawl"]["page_records"][-1]["new_track_count"] == 0


def test_capture_accessibility_pages_wires_capture_and_scroll(monkeypatch) -> None:
    calls = []

    def fake_capture(**kwargs):
        calls.append(("capture", kwargs["scope"]))
        return "OBJECT\ncontainer A - Aux Track\nno object ID: obna\n"

    def fake_scroll(**kwargs):
        calls.append(("scroll", kwargs["window_name"]))

    monkeypatch.setattr("mixprep.protools_ui.capture_accessibility_dump", fake_capture)
    monkeypatch.setattr("mixprep.protools_ui.scroll_accessibility_window", fake_scroll)

    capture = capture_accessibility_pages(
        label="custom",
        expected_tracks=["A", "B"],
        max_pages=2,
        window_name="Edit",
    )

    assert capture["coverage"]["missing_expected_tracks"] == ["B"]
    assert calls == [("capture", "track-headers"), ("scroll", "Edit"), ("capture", "track-headers")]


def test_capture_swift_ax_dump_runs_helper(monkeypatch) -> None:
    calls = {}

    def fake_run(command, **kwargs):
        calls["command"] = command
        return SimpleNamespace(
            returncode=0,
            stdout='{"capture_type":"swift_ax_track_headers","observations":[{"track":"A"}]}',
            stderr="",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    capture = capture_swift_ax_dump(label="custom", window_name="Edit", max_headers=8, expand_closed_folders=True)

    assert capture["capture_type"] == "swift_ax_track_headers"
    assert capture["observations"][0]["track"] == "A"
    assert "--max-headers" in calls["command"]
    assert "8" in calls["command"]
    assert "--expand-closed-folders" in calls["command"]


def test_capture_swift_ax_dump_reports_accessibility_denial(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        return SimpleNamespace(returncode=2, stdout='{"diagnostics":{"accessibility":"not_trusted"}}', stderr="")

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    with pytest.raises(ProToolsUICaptureError, match="Accessibility denied"):
        capture_swift_ax_dump()


def test_import_session_data_via_accessibility_runs_osascript(monkeypatch, tmp_path) -> None:
    template = tmp_path / "pop.ptx"
    template.write_text("template", encoding="utf-8")
    calls = []

    def fake_run(command, **kwargs):
        calls.append({"command": command})
        return SimpleNamespace(
            returncode=0,
            stdout="opening_import_session_data_menu\nadding_all_template_tracks\ntemplate_import_finished\n",
            stderr="",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    result = import_session_data_via_accessibility(template, timeout_seconds=10)

    assert result["method"] == "macos_accessibility"
    assert result["status"] == "imported"
    assert len(calls) == 6
    assert all(call["command"][0] == "osascript" for call in calls)
    joined_input = "\n".join(" ".join(call["command"]) for call in calls)
    assert str(template.resolve().parent) in joined_input
    assert template.name in joined_input
    assert '"Add All"' in joined_input
    assert '"OK"' in joined_input
    assert '"No"' in joined_input
    assert result["steps"][-1] == "template_import_finished"


def test_import_session_data_via_accessibility_reports_denial(monkeypatch, tmp_path) -> None:
    template = tmp_path / "pop.ptx"
    template.write_text("template", encoding="utf-8")

    def fake_run(command, **kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="execution error: osascript is not allowed assistive access. (-1728)",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    with pytest.raises(ProToolsUICaptureError, match="Accessibility denied"):
        import_session_data_via_accessibility(template)


def test_apply_swift_ax_pan_assignments_runs_helper(monkeypatch) -> None:
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[0] == "osascript":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=(
                '{"diagnostics":{"window":"Mix: demo"},'
                '"pan_applications":[{"track":"GtrL","target":-100,"status":"applied"}]}'
            ),
            stderr="",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    result = apply_swift_ax_pan_assignments(
        [{"track_name": "GtrL", "pan_position": -100}],
        max_pages=4,
    )

    assert result["summary"]["applied_count"] == 1
    assert calls[0][0] == "osascript"
    assert "--set-pan" in calls[1]
    assert "GtrL" in calls[1]
    assert "--pan-max-pages" in calls[1]
    assert "4" in calls[1]


def test_apply_swift_ax_output_assignments_runs_helper(monkeypatch) -> None:
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[0] == "osascript":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=(
                '{"diagnostics":{"window":"Edit: demo"},'
                '"output_applications":[{"track":"MainDeccaL","output":"Main 1","status":"applied"}]}'
            ),
            stderr="",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    result = apply_swift_ax_output_assignments(
        [{"track_name": "MainDeccaL", "output_name": "Main 1"}],
    )

    assert result["summary"]["applied_count"] == 1
    assert calls[0][0] == "osascript"
    assert "--set-output" in calls[1]
    assert "MainDeccaL" in calls[1]
    assert "Main 1" in calls[1]
    assert "--output-max-pages" in calls[1]
    assert "80" in calls[1]


def test_apply_swift_ax_output_assignments_supports_track_route_mode(monkeypatch) -> None:
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if command[0] == "osascript":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=(
                '{"diagnostics":{"window":"Edit: demo"},'
                '"output_applications":[{"track":"FX_01","output":"FX","status":"applied"}]}'
            ),
            stderr="",
        )

    monkeypatch.setattr("mixprep.protools_ui.subprocess.run", fake_run)

    result = apply_swift_ax_output_assignments(
        [{"track_name": "FX_01", "output_name": "FX", "route_mode": "track"}],
    )

    assert result["summary"]["applied_count"] == 1
    assert "--set-output-track" in calls[1]
    assert "--set-output" not in calls[1]
