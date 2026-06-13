from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import wave

from typer.testing import CliRunner

from mixprep.build_tracks import ImportTrack
from mixprep.classify_files import ClassifiedAudioFile
from mixprep.cli import _apply_output_routes_for_created_tracks, app
from mixprep.import_audio import ImportAudioError, ImportedAudio


runner = CliRunner()


def test_cli_shows_help() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "Prepare Pro Tools sessions for mixing." in result.output
    assert "session" in result.output
    assert "tracks" in result.output
    assert "routing" in result.output
    assert "preset" in result.output
    assert "stems" in result.output
    assert "export" in result.output


def test_tracks_colorize_loads_default_preset() -> None:
    result = runner.invoke(app, ["tracks", "colorize", "--preset", "presets/default.yaml"])

    assert result.exit_code == 0
    assert "Track colorizing is not implemented yet." in result.output


def test_session_prepare_rejects_bad_preset() -> None:
    result = runner.invoke(app, ["session", "prepare", "--preset", "presets/missing.yaml"])

    assert result.exit_code == 2
    assert "Preset file not found" in result.output


def test_preset_list_shows_template_presets() -> None:
    result = runner.invoke(app, ["preset", "list"])

    assert result.exit_code == 0
    assert "pop" in result.output
    assert "流行立体声混音" in result.output


def test_preset_import_template_tracks_defaults_to_accessibility(monkeypatch, tmp_path: Path) -> None:
    output = tmp_path / "template_import.json"
    calls = {}

    def fake_import(template_path, **kwargs):
        calls["template_path"] = str(template_path)
        calls["timeout_seconds"] = kwargs["timeout_seconds"]
        return {
            "status": "imported",
            "method": "macos_accessibility",
            "template_path": str(template_path),
            "steps": ["template_import_finished"],
        }

    monkeypatch.setattr("mixprep.cli.import_session_data_via_accessibility", fake_import)

    result = runner.invoke(app, ["preset", "import-template-tracks", "pop", "--output", str(output)])

    assert result.exit_code == 0
    assert "Imported template tracks" in result.output
    assert calls["template_path"].endswith("templates/pop.ptx")
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["method"] == "accessibility"
    assert data["response"]["method"] == "macos_accessibility"


def test_preset_merge_ui_writes_merged_index(tmp_path: Path) -> None:
    index = tmp_path / "index.json"
    ui_capture = tmp_path / "ui.json"
    output = tmp_path / "merged.json"
    index.write_text(
        '{"tracks":[{"name":"Vocal_Room","main_output_signalpath_id":"0x1"}]}',
        encoding="utf-8",
    )
    ui_capture.write_text(
        '{"observations":[{"track":"Vocal_Room","ui_main_output_raw":"Bed 1-10",'
        '"ui_object_assignment_raw":"no object"}]}',
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["preset", "merge-ui", str(index), str(ui_capture), "--output", str(output)],
    )

    assert result.exit_code == 0
    assert "Matched 1 UI tracks" in result.output
    merged = json.loads(output.read_text(encoding="utf-8"))
    assert merged["tracks"][0]["ui_main_output"] == "Bed 1-10"
    assert merged["tracks"][0]["ui_object_assignment"] == "no object"


def test_preset_merge_ui_rejects_invalid_json(tmp_path: Path) -> None:
    index = tmp_path / "index.json"
    ui_capture = tmp_path / "ui.json"
    index.write_text("[]", encoding="utf-8")
    ui_capture.write_text('{"observations":[]}', encoding="utf-8")

    result = runner.invoke(
        app,
        ["preset", "merge-ui", str(index), str(ui_capture), "--output", str(tmp_path / "out.json")],
    )

    assert result.exit_code == 2
    assert "must contain an object" in result.output


def test_preset_parse_ui_dump_writes_capture(tmp_path: Path) -> None:
    dump = tmp_path / "page1.txt"
    output = tmp_path / "ui.json"
    dump.write_text(
        """
        OBJECT
        container Vocal_Room - Aux Track
        no input ID: inpt
        Bed 1-10 ID: opna
        no object
        """,
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["preset", "parse-ui-dump", str(dump), "--label", "atmos", "--output", str(output)],
    )

    assert result.exit_code == 0
    assert "1 observations" in result.output
    capture = json.loads(output.read_text(encoding="utf-8"))
    assert capture["label"] == "atmos"
    assert capture["observations"][0]["track"] == "Vocal_Room"
    assert capture["observations"][0]["object_classification"] == "renderer_bed_route"


def test_preset_parse_ui_dump_combines_pages(tmp_path: Path) -> None:
    page1 = tmp_path / "page1.txt"
    page2 = tmp_path / "page2.txt"
    output = tmp_path / "ui.json"
    page1.write_text("OBJECT\ncontainer Vocal_Room - Aux Track\nBed 1-7 ID: opna\n", encoding="utf-8")
    page2.write_text("OBJECT\ncontainer Vocal_Room - Aux Track\nBed 1-10 ID: opna\n", encoding="utf-8")

    result = runner.invoke(
        app,
        ["preset", "parse-ui-dump", str(page1), str(page2), "--label", "atmos", "--output", str(output)],
    )

    assert result.exit_code == 0
    capture = json.loads(output.read_text(encoding="utf-8"))
    assert capture["capture_type"] == "combined_ui_text_dump"
    assert capture["scope"]["page_count"] == 2
    assert capture["observations"][0]["ui_main_output_raw"] == "Bed 1-10"


def test_preset_analyze_index_writes_generic_analysis(tmp_path: Path) -> None:
    index = tmp_path / "index.json"
    output = tmp_path / "analysis.json"
    index.write_text(
        json.dumps(
            {
                "label": "custom",
                "tracks": [
                    {
                        "name": "Music",
                        "type": "TType_RoutingFolder",
                        "format": "TFormat_Stereo",
                        "main_output_signalpath_id": "sp-out",
                    },
                    {
                        "name": "GTR",
                        "type": "TType_Audio",
                        "format": "TFormat_Mono",
                        "parent_folder_name": "Music",
                        "main_output_signalpath_id": "sp-out",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    result = runner.invoke(app, ["preset", "analyze-index", str(index), "--output", str(output)])

    assert result.exit_code == 0
    assert "Wrote template analysis" in result.output
    analysis = json.loads(output.read_text(encoding="utf-8"))
    assert analysis["analysis_type"] == "generic_template_graph"
    assert analysis["folder_tree"]["folders"]["Music"]["children"] == ["GTR"]


def test_preset_dump_ui_writes_raw_and_parsed_capture(monkeypatch, tmp_path: Path) -> None:
    raw_output = tmp_path / "ui.txt"
    parsed_output = tmp_path / "ui.json"

    monkeypatch.setattr(
        "mixprep.cli.capture_accessibility_dump",
        lambda **kwargs: (
            'role="AXStaticText" name="OBJECT"\n'
            'role="AXGroup" name="Vocal_Room - Aux Track"\n'
            'role="AXPopUpButton" name="Bed 1-10" id="opna"\n'
            'role="AXStaticText" name="no object"\n'
        ),
    )

    result = runner.invoke(
        app,
        [
            "preset",
            "dump-ui",
            "--output",
            str(raw_output),
            "--parsed-output",
            str(parsed_output),
            "--label",
            "atmos",
            "--window-name",
            "Edit",
            "--scope",
            "track-headers",
        ],
    )

    assert result.exit_code == 0
    assert "Wrote Pro Tools UI dump" in result.output
    assert raw_output.exists()
    parsed = json.loads(parsed_output.read_text(encoding="utf-8"))
    assert parsed["label"] == "atmos"
    assert parsed["observations"][0]["track"] == "Vocal_Room"
    assert parsed["observations"][0]["object_classification"] == "renderer_bed_route"


def test_preset_crawl_ui_writes_combined_capture(monkeypatch, tmp_path: Path) -> None:
    index = tmp_path / "index.json"
    output = tmp_path / "crawl.json"
    index.write_text(
        '{"tracks":[{"name":"A"},{"name":"B"}]}',
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "mixprep.cli.capture_accessibility_pages",
        lambda **kwargs: {
            "label": kwargs["label"],
            "scope": {"stop_reason": "expected_tracks_complete"},
            "coverage": {
                "captured_track_count": 2,
                "missing_expected_track_count": 0,
                "complete": True,
            },
            "observations": [{"track": "A"}, {"track": "B"}],
        },
    )

    result = runner.invoke(
        app,
        [
            "preset",
            "crawl-ui",
            "--expected-index",
            str(index),
            "--output",
            str(output),
            "--label",
            "custom",
        ],
    )

    assert result.exit_code == 0
    assert "Wrote UI crawl" in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["coverage"]["complete"] is True


def test_preset_ax_dump_writes_swift_capture(monkeypatch, tmp_path: Path) -> None:
    output = tmp_path / "ax.json"

    monkeypatch.setattr(
        "mixprep.cli.capture_swift_ax_dump",
        lambda **kwargs: {
            "capture_type": "swift_ax_track_headers",
            "diagnostics": {"visited_headers": "2", "window": "Edit: custom"},
            "observations": [{"track": "A"}, {"track": "B"}],
        },
    )

    result = runner.invoke(app, ["preset", "ax-dump", "--output", str(output), "--label", "custom"])

    assert result.exit_code == 0
    assert "Wrote Swift AX capture" in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["capture_type"] == "swift_ax_track_headers"
    assert len(data["observations"]) == 2


def test_preset_plan_imports_writes_template_import_plan(tmp_path: Path) -> None:
    audio = tmp_path / "Kick.wav"
    output = tmp_path / "plan.json"
    index = tmp_path / "index.json"
    _write_wave(audio)
    index.write_text(
        json.dumps(
            {
                "label": "unit",
                "tracks": [
                    {
                        "name": "KK_IN",
                        "type": "TType_Audio",
                        "format": "TFormat_Mono",
                        "channel_count": 1,
                        "contains_clips": False,
                        "parent_folder_name": "Drum_Bed",
                        "main_output_signalpath_id": "sp-drum",
                    }
                ],
                "ui_merge": {"ui_coverage_complete": True, "missing_ui_tracks": []},
            }
        ),
        encoding="utf-8",
    )

    result = runner.invoke(app, ["preset", "plan-imports", str(index), str(audio), "--output", str(output)])

    assert result.exit_code == 0
    assert "Wrote template import plan" in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["summary"]["existing_track_count"] == 1
    assert data["imports"][0]["target_track_name"] == "KK_IN"


def test_preset_apply_import_plan_requires_create_tracks_only(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    plan.write_text('{"imports":[]}', encoding="utf-8")

    result = runner.invoke(app, ["preset", "apply-import-plan", str(plan)])

    assert result.exit_code == 2
    assert "Refusing to mutate Pro Tools" in result.output


def test_preset_apply_import_plan_writes_result(monkeypatch, tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    output = tmp_path / "apply.json"
    plan.write_text(
        json.dumps(
            {
                "imports": [
                    {
                        "action": "create_audio_track",
                        "source_path": "Fl1_01.wav",
                        "create_track_name": "MP_woodwinds_Fl1_01",
                        "create_track_format": "TFormat_Mono",
                        "route_signalpath_id": "sp-ww",
                        "route_signalpath_source": "child_main_receiver_output",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def call(self, method, body=None, **kwargs):
            if method == "CId_GetTrackList":
                return {"track_list": [{"id": "ref-1", "name": "WW_Frist"}]}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-ww"]}
            if method == "CId_CreateNewTracks":
                return {"created_track_ids": ["new-1"]}
            return {}

    monkeypatch.setattr("mixprep.cli.PtClient", FakeClient)

    result = runner.invoke(
        app,
        [
            "preset",
            "apply-import-plan",
            str(plan),
            "--create-tracks-only",
            "--output",
            str(output),
            "--host",
            "127.0.0.1",
            "--port",
            "31416",
        ],
    )

    assert result.exit_code == 0
    assert "Created 1 tracks" in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["created_tracks"][0]["track_id"] == "new-1"


def test_preset_apply_import_plan_can_import_audio_to_existing_tracks(monkeypatch, tmp_path: Path) -> None:
    audio = tmp_path / "Kick.wav"
    audio.write_bytes(b"fake")
    plan = tmp_path / "plan.json"
    output = tmp_path / "apply.json"
    plan.write_text(
        json.dumps(
            {
                "imports": [
                    {
                        "action": "use_existing_track",
                        "source_path": str(audio),
                        "detected_role": "drums",
                        "target_track_name": "KK_IN",
                        "parent_folder_name": "Drum",
                        "route_signalpath_id": "sp-kk",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def call(self, method, body=None, **kwargs):
            if method == "CId_GetTrackList":
                return {"track_list": [{"id": "track-1", "name": "KK_IN", "type": "TType_Audio"}]}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-kk"]}
            if method == "CId_ImportAudioToClipList":
                return {"clip_ids": ["clip-1"]}
            if method == "CId_SpotClipsByID":
                return {}
            return {}

    monkeypatch.setattr("mixprep.cli.PtClient", FakeClient)

    result = runner.invoke(
        app,
        [
            "preset",
            "apply-import-plan",
            str(plan),
            "--import-audio",
            "--output",
            str(output),
        ],
    )

    assert result.exit_code == 0
    assert "Imported 1 audio files; spotted 1 clips." in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["summary"]["import_target_count"] == 1
    assert data["audio_import"]["summary"] == {"imported_count": 1, "spotted_count": 1}
    assert data["audio_import"]["imported"][0]["track_name"] == "KK_IN"


def test_preset_prepare_import_blocks_execute_on_session_format_mismatch(monkeypatch, tmp_path: Path) -> None:
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    _write_wave(audio_dir / "Kick.wav")
    work_dir = tmp_path / "work"
    calls: list[str] = []

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def call(self, method, body=None, **kwargs):
            calls.append(method)
            if method == "CId_GetSessionSampleRate":
                return {"sample_rate": "SR_44100"}
            if method == "CId_GetSessionBitDepth":
                return {"current_setting": "BitDepth_16"}
            return {}

    monkeypatch.setattr("mixprep.cli.PtClient", FakeClient)
    monkeypatch.setattr(
        "mixprep.cli.read_current_template_index",
        lambda client, label: {"label": label, "summary": {"track_count": 0}, "tracks": []},
    )
    monkeypatch.setattr(
        "mixprep.cli.classify_audio_files",
        lambda *args, **kwargs: [
            ClassifiedAudioFile(
                path=work_dir / "copied_audio" / "Kick.wav",
                channel_count=1,
                duration_seconds=1.0,
                detected_role="drums",
                target_track="KK_IN",
                confidence=1.0,
                classifier_source="test",
            )
        ],
    )
    monkeypatch.setattr(
        "mixprep.cli.rename_classified_files",
        lambda classified: {item.path: item.path for item in classified},
    )
    monkeypatch.setattr(
        "mixprep.cli.organize_classified_files",
        lambda classified, root: {"drums": [item.path for item in classified]},
    )
    monkeypatch.setattr("mixprep.cli.plan_template_imports", lambda index, classified: SimpleNamespace())
    monkeypatch.setattr(
        "mixprep.cli.template_import_plan_to_dict",
        lambda plan: {"summary": {"import_count": 1}, "imports": []},
    )
    monkeypatch.setattr(
        "mixprep.cli.apply_create_tracks_from_import_plan",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not mutate Pro Tools")),
    )

    result = runner.invoke(
        app,
        [
            "preset",
            "prepare-import",
            "--audio-dir",
            str(audio_dir),
            "--work-dir",
            str(work_dir),
            "--preset",
            "pop",
            "--execute",
        ],
    )

    assert result.exit_code == 4
    assert "48kHz/24-bit" in result.output
    assert "CId_GetSessionSampleRate" in calls
    assert "CId_GetSessionBitDepth" in calls
    report = json.loads((work_dir / "workflow_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "blocked_format_mismatch"
    assert report["session_format"]["sample_rate"] == 44_100
    assert report["session_format"]["bit_depth"] == 16


def test_preset_prepare_import_records_session_format_on_dry_run(monkeypatch, tmp_path: Path) -> None:
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    _write_wave(audio_dir / "Kick.wav")
    work_dir = tmp_path / "work"

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def call(self, method, body=None, **kwargs):
            if method == "CId_GetSessionSampleRate":
                return {"sample_rate": "SR_48000"}
            if method == "CId_GetSessionBitDepth":
                return {"current_setting": "BitDepth_24"}
            return {}

    monkeypatch.setattr("mixprep.cli.PtClient", FakeClient)
    monkeypatch.setattr(
        "mixprep.cli.read_current_template_index",
        lambda client, label: {"label": label, "summary": {"track_count": 1}, "tracks": []},
    )
    monkeypatch.setattr(
        "mixprep.cli.classify_audio_files",
        lambda *args, **kwargs: [
            ClassifiedAudioFile(
                path=work_dir / "copied_audio" / "Kick.wav",
                channel_count=1,
                duration_seconds=1.0,
                detected_role="drums",
                target_track="KK_IN",
                confidence=1.0,
                classifier_source="test",
            )
        ],
    )
    monkeypatch.setattr(
        "mixprep.cli.rename_classified_files",
        lambda classified: {item.path: item.path for item in classified},
    )
    monkeypatch.setattr(
        "mixprep.cli.organize_classified_files",
        lambda classified, root: {"drums": [item.path for item in classified]},
    )
    monkeypatch.setattr("mixprep.cli.plan_template_imports", lambda index, classified: SimpleNamespace())
    monkeypatch.setattr(
        "mixprep.cli.template_import_plan_to_dict",
        lambda plan: {"summary": {"import_count": 1}, "imports": []},
    )

    result = runner.invoke(
        app,
        [
            "preset",
            "prepare-import",
            "--audio-dir",
            str(audio_dir),
            "--work-dir",
            str(work_dir),
            "--preset",
            "pop",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    report = json.loads((work_dir / "workflow_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "planned"
    assert report["session_format"]["ok"] is True
    assert report["session_format"]["sample_rate"] == 48_000
    assert report["session_format"]["bit_depth"] == 24


def test_preset_route_gaps_writes_unresolved_route_report(tmp_path: Path) -> None:
    plan = tmp_path / "plan.json"
    output = tmp_path / "gaps.json"
    plan.write_text(
        json.dumps(
            {
                "imports": [
                    {
                        "action": "create_audio_track",
                        "source_path": "Piano.L.wav",
                        "create_track_name": "Piano_L",
                        "route_reference_track_name": "Piano",
                        "route_signalpath_id": None,
                        "route_signalpath_source": "unresolved_receiver_input",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = runner.invoke(app, ["preset", "route-gaps", str(plan), "--output", str(output)])

    assert result.exit_code == 0
    assert "1 routes require UI-assisted resolution" in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["unresolved_routes"][0]["route_reference_track_name"] == "Piano"


def test_preset_index_current_writes_template_index(monkeypatch, tmp_path: Path) -> None:
    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def call(self, method, body=None, **kwargs):
            if method == "CId_GetSessionName":
                return {"session_name": "Song"}
            if method == "CId_GetTrackList":
                return {
                    "track_list": [
                        {"id": "1", "name": "Drum_Bed", "type": "TType_RoutingFolder", "format": "TFormat_7_1_2"},
                        {"id": "2", "name": "Kick", "type": "TType_Audio", "format": "TFormat_Mono"},
                    ]
                }
            if method == "CId_GetTrackMainOutputAssignments":
                track_id = body["track_ids"][0]
                return {"signalpath_ids": ["sp-bed" if track_id == "1" else "sp-kick"]}
            return {}

    output = tmp_path / "index.json"
    monkeypatch.setattr("mixprep.cli.PtClient", FakeClient)

    result = runner.invoke(
        app,
        [
            "preset",
            "index-current",
            "--label",
            "atmos",
            "--output",
            str(output),
            "--host",
            "127.0.0.1",
            "--port",
            "31416",
        ],
    )

    assert result.exit_code == 0
    assert "Wrote template index" in result.output
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["label"] == "atmos"
    assert data["summary"]["track_count"] == 2
    assert data["tracks"][0]["channel_count"] == 10


def test_session_prepare_runs_template_audio_pipeline(monkeypatch, tmp_path: Path) -> None:
    audio = tmp_path / "Kick.wav"
    audio.write_bytes(b"not a real wav")
    calls: list[str] = []

    monkeypatch.setattr("mixprep.cli.PtClient", lambda timeout_seconds: object())

    def fake_build_session(client, template, audio_files):
        calls.append(f"build:{len(audio_files)}")
        return SimpleNamespace(
            preset_key="pop",
            folder_tracks=(SimpleNamespace(id="f1", name="Drum_Bus"),),
            import_tracks=(ImportTrack("t1", "MP_drums_Kick", audio, "drums", "drums", "sp1"),)
        )

    def fake_import(client, import_tracks):
        calls.append(f"import:{len(import_tracks)}")
        return SimpleNamespace(imported=(ImportedAudio(audio, "t1", "MP_drums_Kick", "c1"),), spotted_count=1)

    def fake_strip(client, imported):
        calls.append(f"strip:{len(imported)}")
        return SimpleNamespace(before_count=1, after_count=1)

    monkeypatch.setattr("mixprep.cli.build_session_from_preset", fake_build_session)
    monkeypatch.setattr("mixprep.cli.import_audio_to_tracks", fake_import)
    monkeypatch.setattr("mixprep.cli.strip_silence_on_imports", fake_strip)

    result = runner.invoke(app, ["session", "prepare", "--preset", "pop", "--audio-dir", str(tmp_path)])

    assert result.exit_code == 0
    assert calls == ["build:1", "import:1", "strip:1"]
    assert "Strip silence report: 1 -> 1 clips." in result.output


def test_session_prepare_dry_run_prints_plan_without_pt_client(monkeypatch, tmp_path: Path) -> None:
    _write_wave(tmp_path / "LV.wav")

    def fail_client(*args, **kwargs):
        raise AssertionError("dry-run should not create a Pro Tools client")

    monkeypatch.setattr("mixprep.cli.PtClient", fail_client)

    result = runner.invoke(
        app,
        ["session", "prepare", "--preset", "pop", "--audio-dir", str(tmp_path), "--dry-run"],
    )

    assert result.exit_code == 0
    assert "Dry run for preset 'pop'" in result.output
    assert "Classification results:" in result.output
    assert "LV.wav: role=lead_vocal" in result.output
    assert "Routing assignments:" in result.output
    assert "Estimated import count: 1" in result.output


def test_session_prepare_continues_after_import_errors(monkeypatch, tmp_path: Path) -> None:
    bad_import = tmp_path / "Snare.wav"
    good = tmp_path / "Tom.wav"
    for path in (bad_import, good):
        path.write_bytes(b"not a real wav")

    monkeypatch.setattr("mixprep.cli.PtClient", lambda timeout_seconds: object())

    def fake_build_session(client, template, audio_files):
        tracks = []
        for audio in audio_files:
            role = audio.detected_role
            tracks.append(
                ImportTrack(
                    f"track-{audio.path.stem}",
                    f"MP_{role}_{audio.path.stem}",
                    audio.path,
                    role,
                    "drums",
                    "sp1",
                )
            )
        return SimpleNamespace(
            preset_key="pop",
            folder_tracks=(SimpleNamespace(id="f1", name="Drum_Bus"),),
            import_tracks=tuple(tracks),
        )

    def fake_import(client, import_tracks):
        track = import_tracks[0]
        if track.source_path == bad_import:
            raise ImportAudioError("cannot import file")
        return SimpleNamespace(imported=(ImportedAudio(track.source_path, track.id, track.name, "clip1"),))

    monkeypatch.setattr("mixprep.cli.build_session_from_preset", fake_build_session)
    monkeypatch.setattr("mixprep.cli.import_audio_to_tracks", fake_import)
    monkeypatch.setattr(
        "mixprep.cli.strip_silence_on_imports",
        lambda client, imported: SimpleNamespace(before_count=len(imported), after_count=len(imported)),
    )

    result = runner.invoke(app, ["session", "prepare", "--preset", "pop", "--audio-dir", str(tmp_path)])

    assert result.exit_code == 0
    assert "Import failed for Snare.wav" in result.output
    assert "Imported 1 audio files." in result.output


def test_apply_output_routes_uses_track_mode_for_named_ui_bus(monkeypatch) -> None:
    calls = []

    def fake_apply(assignments, *, timeout_seconds):
        calls.append((assignments, timeout_seconds))
        return {"summary": {"requested_count": len(assignments)}}

    monkeypatch.setattr("mixprep.cli.apply_swift_ax_output_assignments", fake_apply)

    result = _apply_output_routes_for_created_tracks(
        [
            SimpleNamespace(
                track_name="MainDeccDup",
                route_reference_track_name="Double",
                route_signalpath_source="ui_named_output_bus",
            ),
            SimpleNamespace(
                track_name="MainDecc",
                route_reference_track_name="Main 1",
                route_signalpath_source="ui_main_aux_input_bus",
            ),
        ],
        timeout=10,
    )

    assert result["summary"]["requested_count"] == 2
    assert calls == [
        (
            [
                {"track_name": "MainDeccDup", "output_name": "Double", "route_mode": "track"},
                {"track_name": "MainDecc", "output_name": "Main 1", "route_mode": "output"},
            ],
            30.0,
        )
    ]


def test_audio_organize_reports_audio_metadata(tmp_path: Path) -> None:
    _write_wave(tmp_path / "LV.wav")

    result = runner.invoke(app, ["audio", "organize", "--audio-dir", str(tmp_path), "--preset", "pop"])

    assert result.exit_code == 0
    assert "Found 1 audio files" in result.output
    assert "LV.wav" in result.output
    assert "wav" in result.output
    assert "mono" in result.output
    assert "lead_vocal" in result.output
    assert "Lead Vocal" in result.output


def test_clips_strip_silence_uses_named_preset(monkeypatch) -> None:
    calls = {}

    monkeypatch.setattr("mixprep.cli.PtClient", lambda timeout_seconds: object())

    def fake_strip_tracks(client, track_names, **kwargs):
        calls["track_names"] = track_names
        calls["kwargs"] = kwargs
        return SimpleNamespace(before_count=2, after_count=1)

    monkeypatch.setattr("mixprep.cli.strip_silence_on_tracks", fake_strip_tracks)

    result = runner.invoke(app, ["clips", "strip-silence", "--preset", "drums", "--track", "Kick"])

    assert result.exit_code == 0
    assert calls["track_names"] == ["Kick"]
    assert calls["kwargs"]["threshold_db"] == -58.0
    assert calls["kwargs"]["fade_ms"] == 5.0
    assert calls["kwargs"]["min_clip_ms"] == 500.0
    assert "Strip silence (drums) on Kick: 2 -> 1 clips." in result.output


def test_stems_plan_lists_preset_groups() -> None:
    result = runner.invoke(app, ["stems", "plan", "--preset", "pop"])

    assert result.exit_code == 0
    assert "drums" in result.output
    assert "Drums" in result.output


def test_export_stems_prints_dry_run_plan(monkeypatch, tmp_path: Path) -> None:
    class FakeClient:
        def call(self, method, body=None, **kwargs):
            responses = {
                "CId_GetTrackList": {"track_list": [{"id": "1", "name": "OH"}]},
                "CId_GetSessionName": {"session_name": "Song"},
                "CId_GetSessionSampleRate": {"sample_rate": "SR_48000"},
                "CId_GetSessionStartEnd": {"start": "0", "end": "100"},
            }
            return responses.get(method, {})

    monkeypatch.setattr("mixprep.cli.PtClient", lambda timeout_seconds: FakeClient())

    result = runner.invoke(app, ["export", "stems", "--preset", "pop", "--output-dir", str(tmp_path)])

    assert result.exit_code == 0
    assert '"dry_run": true' in result.output
    assert "Song_" in result.output


def test_validate_command_reports_success(monkeypatch) -> None:
    class FakeClient:
        def call(self, method, body=None, **kwargs):
            if method == "CId_GetTrackList":
                return {"track_list": [{"id": "1", "name": "OH"}]}
            if method == "CId_GetTrackMainOutputAssignments":
                return {
                    "track_output_assignments": [
                        {
                            "track_id": "1",
                            "track_name": "OH",
                            "output_signalpath_id": "0x300000a0",
                            "output_name": "Drum",
                        }
                    ]
                }
            return {}

    monkeypatch.setattr("mixprep.cli.PtClient", lambda timeout_seconds: FakeClient())
    monkeypatch.setattr(
        "mixprep.cli.validate_session_routing",
        lambda client, preset: {"ok": True, "tracks_checked": 1, "issues": [], "preset": preset.key},
    )

    result = runner.invoke(app, ["validate", "--preset", "pop"])

    assert result.exit_code == 0
    assert "Routing matches preset 'pop'" in result.output


def test_report_writes_markdown_and_json(monkeypatch, tmp_path: Path) -> None:
    class FakeClient:
        def call(self, method, body=None, **kwargs):
            if method == "CId_GetTrackList":
                return {"track_list": [{"id": "1", "name": "OH", "format": "TFormat_Stereo"}]}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"track_output_assignments": []}
            if method == "CId_GetClipList":
                return {"clip_list": [{"id": "clip1", "name": "Kick"}]}
            return {}

    monkeypatch.setattr("mixprep.cli.PtClient", lambda timeout_seconds: FakeClient())

    result = runner.invoke(app, ["report", "--preset", "pop", "--output-dir", str(tmp_path)])

    assert result.exit_code == 0
    assert (tmp_path / "mixprep_report.md").exists()
    assert (tmp_path / "mixprep_report.json").exists()


def test_audio_merge_numbered_concatenates_same_stem_numbered_fragments(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "merged"
    source.mkdir()
    _write_wave(source / "Cb_02.wav", frames=20)
    _write_wave(source / "Cb_01.wav", frames=10)
    _write_wave(source / "W1_05-L.wav", frames=30)
    _write_wave(source / "Timp.Roll._01.L.wav", frames=10)
    _write_wave(source / "Tam-Tam..R.wav", frames=10)
    _write_wave(source / "._W1_05-L.wav", frames=30)

    result = runner.invoke(app, ["audio", "merge-numbered", "--source-dir", str(source), "--output-dir", str(output)])

    assert result.exit_code == 0
    assert sorted(path.name for path in output.iterdir()) == [
        "Cb.wav",
        "Tam-Tam.R.wav",
        "Timp.Roll.L.wav",
        "W1-L.wav",
    ]
    with wave.open(str(output / "Cb.wav"), "rb") as handle:
        assert handle.getnframes() == 30


def _write_wave(path: Path, *, frames: int = 48_000) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(3)
        handle.setframerate(48_000)
        handle.writeframes(b"\x00\x00\x00" * frames)
