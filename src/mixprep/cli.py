"""Command line interface for MixPrep."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any, Mapping, Optional, Sequence

import typer
from rich.console import Console

from mixprep.build_tracks import BuildTracksResult, ImportTrack, build_import_tracks
from mixprep.audio_classify import AudioContentClassifier
from mixprep.classify_files import (
    AUDIO_EXTENSIONS,
    ClassifiedAudioFile,
    classify_audio_file,
    classify_audio_files,
    is_supported_audio_path,
    organize_classified_files,
    rename_classified_files,
)
from mixprep.config import ConfigError, load_preset
from mixprep.export_stems import (
    StemExportError,
    define_stem_groups,
    load_export_preset,
    plan_stem_export,
    validate_session_routing,
)
from mixprep.import_audio import ImportedAudio, import_audio_to_tracks
from mixprep.numbered_audio_merge import merge_numbered_audio_fragments
from mixprep.pt_sdk import PtClient, PtError
from mixprep.presets import load_mixprep_preset
from mixprep.protools_ui import (
    ProToolsUICaptureError,
    apply_swift_ax_output_assignments,
    apply_swift_ax_pan_assignments,
    capture_accessibility_pages,
    capture_accessibility_dump,
    capture_swift_ax_dump,
    combine_ui_captures,
    import_session_data_via_accessibility,
    parse_ui_dump,
    parse_ui_dump_file,
)
from mixprep.reports import generate_session_report, write_session_report
from mixprep.session_pipeline import build_session_from_preset
from mixprep.session_format import (
    EXPECTED_SESSION_BIT_DEPTH,
    EXPECTED_SESSION_SAMPLE_RATE,
    format_session_audio_requirement,
    validate_session_audio_format,
)
from mixprep.strip_silence import strip_silence_on_imports, strip_silence_on_tracks
from mixprep.strip_silence_presets import load_strip_silence_preset
from mixprep.template_analysis import analyze_template_index
from mixprep.template_index import (
    TemplateIndexError,
    load_json_mapping,
    merge_template_index_with_ui,
    read_current_template_index,
    write_json_mapping,
)
from mixprep.template_import_plan import plan_template_imports, template_import_plan_to_dict
from mixprep.template_import_execute import (
    apply_create_tracks_from_import_plan,
    template_import_apply_result_to_dict,
)
from mixprep.template_presets import load_template_presets
from mixprep.template_route_gaps import unresolved_route_gaps

app = typer.Typer(
    name="mixprep",
    help="Prepare Pro Tools sessions for mixing.",
    no_args_is_help=True,
)
session_app = typer.Typer(help="Inspect and prepare Pro Tools sessions.")
audio_app = typer.Typer(help="Scan and organize source audio files.")
clips_app = typer.Typer(help="Edit clips in the active session.")
tracks_app = typer.Typer(help="Inspect and organize session tracks.")
routing_app = typer.Typer(help="Create and validate session routing.")
preset_app = typer.Typer(help="Inspect template-backed presets.")
stems_app = typer.Typer(help="Plan stem groups and exports.")
export_app = typer.Typer(help="Plan exports from the active session.")
console = Console()


@app.callback()
def main() -> None:
    """MixPrep command line entry point."""


@app.command("validate")
def validate(
    preset: str = typer.Option("pop", help="Template preset key: pop, classical, or atmos."),
    timeout: float = typer.Option(5.0, help="Connection timeout in seconds."),
) -> None:
    """Re-read the active session and validate routing against a preset."""
    try:
        structured_preset = load_export_preset(preset)
        client = PtClient(timeout_seconds=timeout)
        result = validate_session_routing(client, structured_preset)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    except PtError as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc

    if result["ok"]:
        console.print(f"[green]Routing matches preset '{structured_preset.key}' ({result['tracks_checked']} checks).[/green]")
        return
    console.print(f"[yellow]Routing validation found issues for preset '{structured_preset.key}'.[/yellow]")
    console.print(json.dumps(result, indent=2, ensure_ascii=False))
    raise typer.Exit(code=1)


@app.command("report")
def report(
    preset: str = typer.Option("pop", help="Template preset key: pop, classical, or atmos."),
    output_dir: Path = typer.Option(Path("."), help="Directory for Markdown and JSON reports."),
    timeout: float = typer.Option(5.0, help="Connection timeout in seconds."),
) -> None:
    """Generate Markdown and JSON reports for the active session."""
    try:
        structured_preset = load_export_preset(preset)
        client = PtClient(timeout_seconds=timeout)
        session_report = generate_session_report(client, structured_preset)
        markdown_path, json_path = write_session_report(session_report, output_dir)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    except (OSError, PtError) as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc

    console.print(f"[green]Wrote report: {markdown_path}[/green]")
    console.print(f"[green]Wrote report: {json_path}[/green]")


@session_app.command("status")
def session_status(
    timeout: float = typer.Option(5.0, help="Connection timeout in seconds."),
    host: str = typer.Option("localhost", help="PTSL gRPC host."),
    port: int = typer.Option(31416, help="PTSL gRPC port."),
) -> None:
    """Check whether a Pro Tools session is available."""
    client = PtClient(host=host, port=port, timeout_seconds=timeout)
    try:
        if client.is_session_available():
            console.print("[green]Pro Tools session is available.[/green]")
        else:
            console.print("[yellow]No Pro Tools session is available.[/yellow]")
    except PtError as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc


@session_app.command("prepare")
def session_prepare(
    preset: Optional[str] = typer.Option("pop", help="Template preset key or path to a YAML preset."),
    audio_dir: Optional[Path] = typer.Option(None, help="Directory containing WAV, AIFF, or MP3 files."),
    config: str = typer.Option("presets/session_templates.yaml", help="Path to template preset config."),
    timeout: float = typer.Option(5.0, help="Connection timeout in seconds."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Plan the pipeline without mutating Pro Tools."),
) -> None:
    """Create a template-backed session, build tracks, import audio, and strip silence."""
    if preset is not None and (preset.endswith(".yaml") or "/" in preset):
        try:
            load_preset(preset)
        except ConfigError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=2) from exc
        console.print("[cyan]YAML-only session preparation is not implemented yet; use --preset pop|classical|atmos.[/cyan]")
        return

    try:
        template_presets = load_template_presets(config)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    preset_key = (preset or "pop").lower()
    template = template_presets.get(preset_key)
    if template is None:
        console.print(f"[red]Unknown template preset: {preset_key}[/red]")
        raise typer.Exit(code=2)

    audio_files: list[ClassifiedAudioFile] = []
    if audio_dir is not None:
        try:
            structured_preset = load_mixprep_preset(Path("presets") / f"{preset_key}.yaml")
        except ConfigError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=2) from exc
        audio_files = classify_audio_files(
            audio_dir,
            structured_preset.classification_rules,
            track_templates=structured_preset.track_templates,
        )

    if dry_run:
        _print_dry_run(template, audio_files)
        return

    client = PtClient(timeout_seconds=timeout)
    try:
        console.print("[cyan]1/4 Building preset track layout...[/cyan]")
        session_result = build_session_from_preset(client, template, audio_files)
        route_count = len(getattr(session_result, "routes", {}) or {})
        console.print(
            f"[green]Resolved {route_count} template routes and created "
            f"{len(session_result.import_tracks)} import tracks from {session_result.preset_key} preset.[/green]"
        )
        import_tracks = session_result.import_tracks
        console.print("[cyan]2/4 Importing audio...[/cyan]")
        imported = _import_audio_resilient(client, import_tracks)
        console.print(f"[green]Imported {len(imported)} audio files.[/green]")
        console.print("[cyan]3/4 Running strip silence...[/cyan]")
        strip_result = strip_silence_on_imports(client, imported)
        console.print(
            f"[green]Strip silence report: {strip_result.before_count} -> "
            f"{strip_result.after_count} clips.[/green]"
        )
        console.print("[cyan]4/4 Prepare complete.[/cyan]")
    except (OSError, PtError) as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc


@audio_app.command("organize")
def audio_organize(
    audio_dir: Path = typer.Option(..., help="Directory containing WAV, AIFF, or MP3 files."),
    preset: str = typer.Option("pop", help="Classification preset key."),
    content_recognition: bool = typer.Option(False, "--content-recognition", help="Run audio content recognition."),
    analysis_mode: str = typer.Option("full", help="Content analysis mode: full or fast."),
) -> None:
    """Scan and report source audio files."""
    try:
        structured_preset = load_mixprep_preset(Path("presets") / f"{preset.lower()}.yaml")
        audio_files = classify_audio_files(
            audio_dir,
            structured_preset.classification_rules,
            track_templates=structured_preset.track_templates,
            audio_content_classifier=AudioContentClassifier(analysis_mode=analysis_mode) if content_recognition else None,
        )
    except (ConfigError, OSError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    console.print(f"[cyan]Found {len(audio_files)} audio files in {audio_dir}.[/cyan]")
    for item in audio_files:
        duration = f"{item.duration_seconds:.2f}s" if item.duration_seconds is not None else "unknown"
        role = f"{item.detected_role}:{item.detected_detail}" if item.detected_detail else item.detected_role
        console.print(
            f"{item.path.name}\t{item.path.suffix.lower().lstrip('.')}\t{item.channel_format}\t"
            f"{duration}\t{role}\t{item.target_track}\t{item.confidence}"
        )


@audio_app.command("merge-numbered")
def audio_merge_numbered(
    source_dir: Path = typer.Option(..., "--source-dir", help="Directory containing numbered source audio fragments."),
    output_dir: Path = typer.Option(..., "--output-dir", help="Directory for merged test audio files."),
) -> None:
    """Concatenate same-name numbered audio fragments into a compact test set."""
    try:
        result = merge_numbered_audio_fragments(source_dir, output_dir)
    except OSError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Wrote merged numbered audio set: {result.output_dir}[/green]")
    console.print(f"[cyan]{len(result.items)} files written; skipped fragments={result.skipped_count}[/cyan]")


@clips_app.command("strip-silence")
def clips_strip_silence(
    preset: str = typer.Option(
        "conservative",
        help="Strip-silence preset: drums, vocals, guitars, or conservative.",
    ),
    track: Optional[str] = typer.Option(None, "--track", help="Optional track name to process."),
    timeout: float = typer.Option(5.0, help="Connection timeout in seconds."),
) -> None:
    """Run strip-silence cleanup with a named preset."""
    try:
        strip_preset = load_strip_silence_preset(preset)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    client = PtClient(timeout_seconds=timeout)
    try:
        result = strip_silence_on_tracks(
            client,
            [track or "selected track"],
            threshold_db=strip_preset.threshold_db,
            fade_ms=strip_preset.fade_ms,
            min_clip_ms=strip_preset.min_clip_ms,
            fade_preset_name=strip_preset.fade_preset_name,
        )
    except PtError as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc

    target = track or "selected track"
    console.print(
        f"[green]Strip silence ({strip_preset.name}) on {target}: "
        f"{result.before_count} -> {result.after_count} clips.[/green]"
    )


@tracks_app.command("list")
def tracks_list() -> None:
    """Stub for listing tracks in the active session."""
    console.print("[cyan]Track listing is not implemented yet.[/cyan]")


@tracks_app.command("colorize")
def tracks_colorize(
    preset: str = typer.Option("presets/default.yaml", help="Path to a YAML preset."),
) -> None:
    """Stub for applying preset colors to tracks."""
    try:
        load_preset(preset)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print("[cyan]Track colorizing is not implemented yet.[/cyan]")


@routing_app.command("validate")
def routing_validate() -> None:
    """Stub for validating routing in the active session."""
    console.print("[cyan]Routing validation is not implemented yet.[/cyan]")


@routing_app.command("build")
def routing_build() -> None:
    """Stub for building standard routing in the active session."""
    console.print("[cyan]Routing build is not implemented yet.[/cyan]")


@preset_app.command("list")
def preset_list(
    config: str = typer.Option("presets/session_templates.yaml", help="Path to template preset config."),
) -> None:
    """List configured Pro Tools template presets."""
    try:
        presets = load_template_presets(config)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    for key, preset in presets.items():
        status = "found" if preset.template_exists else "missing"
        console.print(f"{key}\t{preset.display_name}\t{preset.template_path}\t{status}")


@preset_app.command("import-template-tracks")
def preset_import_template_tracks(
    preset: str = typer.Argument(..., help="Template preset key: pop, classical, or atmos."),
    config: str = typer.Option("presets/session_templates.yaml", help="Path to template preset config."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Optional import result JSON path."),
    timeout: float = typer.Option(30.0, help="PTSL connection timeout in seconds."),
    host: str = typer.Option("localhost", help="PTSL gRPC host."),
    port: int = typer.Option(31416, help="PTSL gRPC port."),
    method: str = typer.Option("accessibility", "--method", help="Template import method: accessibility or ptsl."),
) -> None:
    """Import all tracks from a bundled template into the currently open session."""
    try:
        template_presets = load_template_presets(config)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    preset_key = preset.lower()
    template = template_presets.get(preset_key)
    if template is None:
        console.print(f"[red]Unknown template preset: {preset_key}[/red]")
        raise typer.Exit(code=2)
    if not template.template_exists:
        console.print(f"[red]Template file not found: {template.template_path}[/red]")
        raise typer.Exit(code=2)

    method_key = method.strip().lower()
    if method_key not in {"accessibility", "ptsl"}:
        console.print(f"[red]Unknown template import method: {method}[/red]")
        raise typer.Exit(code=2)

    body: dict[str, Any] | None = None
    attempts: list[dict[str, Any]] = []
    if method_key == "accessibility":
        try:
            result = import_session_data_via_accessibility(
                template.template_path,
                timeout_seconds=max(timeout, 60.0),
            )
        except ProToolsUICaptureError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=1) from exc
    else:
        try:
            client = PtClient(host=host, port=port, timeout_seconds=timeout)
            result: Any | None = None
            last_error: PtError | None = None
            for candidate in _template_import_payloads(template.template_path):
                try:
                    body = candidate
                    result = client.call("CId_Import", candidate)
                    attempts.append({"ok": True, "request": candidate})
                    break
                except PtError as exc:
                    last_error = exc
                    attempts.append({"ok": False, "request": candidate, "error": str(exc)})
            if result is None or body is None:
                raise last_error or PtError("CId_Import failed for every template import payload.")
        except PtError as exc:
            _print_pt_error(exc)
            raise typer.Exit(code=1) from exc

    data = {
        "preset": preset_key,
        "template_path": str(template.template_path),
        "status": "imported",
        "method": method_key,
        "request": body,
        "attempts": attempts,
        "response": result,
    }
    if output is not None:
        output_path = write_json_mapping(data, output)
        console.print(f"[green]Wrote template import result: {output_path}[/green]")
    else:
        console.print(json.dumps(data, indent=2, ensure_ascii=False))
    console.print(f"[green]Imported template tracks from {template.template_path}.[/green]")


@preset_app.command("inspect")
def preset_inspect(
    preset: str = typer.Argument(..., help="Preset key, for example pop, classical, or atmos."),
    config: str = typer.Option("presets/session_templates.yaml", help="Path to template preset config."),
) -> None:
    """Inspect a configured Pro Tools template preset."""
    try:
        presets = load_template_presets(config)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    template = presets.get(preset.lower())
    if template is None:
        console.print(f"[red]Unknown template preset: {preset}[/red]")
        raise typer.Exit(code=2)

    console.print(f"name: {template.display_name}")
    console.print(f"template: {template.template_path}")
    console.print(f"open_mode: {template.open_mode}")
    console.print("track_build_specs:")
    console.print(f"  main_output: {template.track_build_specs.main_output}")
    console.print("  template_groups:")
    for folder in template.track_build_specs.folders:
        output = folder.output or template.track_build_specs.main_output
        console.print(f"    {folder.name} ({folder.format}) -> {output}")
    console.print("  targets:")
    for role, target in template.track_build_specs.targets.items():
        reference = f", reference={target.reference_track}" if target.reference_track else ""
        console.print(f"    {role}: {target.folder} ({target.format}{reference})")


@preset_app.command("merge-ui")
def preset_merge_ui(
    index: Path = typer.Argument(..., help="PTSL template index JSON path."),
    ui_capture: Path = typer.Argument(..., help="UI capture JSON path."),
    output: Path = typer.Option(..., "--output", "-o", help="Merged template index JSON path."),
    include_raw: bool = typer.Option(False, "--include-raw", help="Include raw UI observations in merge metadata."),
) -> None:
    """Merge UI-sourced Pro Tools fields into a template index JSON."""
    try:
        template_index = load_json_mapping(index)
        ui_data = load_json_mapping(ui_capture)
        merged = merge_template_index_with_ui(template_index, ui_data, include_raw_ui_observations=include_raw)
        output_path = write_json_mapping(merged, output)
    except TemplateIndexError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    except OSError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    ui_merge = merged["ui_merge"]
    console.print(f"[green]Wrote merged template index: {output_path}[/green]")
    console.print(
        f"[cyan]Matched {ui_merge['matched_track_count']} UI tracks; "
        f"{ui_merge['unmatched_ui_track_count']} UI tracks did not match the template index.[/cyan]"
    )
    if ui_merge["renderer_object_candidate_count"]:
        console.print(
            f"[yellow]Renderer object candidates: "
            f"{', '.join(ui_merge['renderer_object_candidates'])}[/yellow]"
        )


@preset_app.command("analyze-index")
def preset_analyze_index(
    index: Path = typer.Argument(..., help="Template index or merged template index JSON path."),
    output: Path = typer.Option(..., "--output", "-o", help="Template analysis JSON path to write."),
    label: Optional[str] = typer.Option(None, help="Optional analysis label override."),
) -> None:
    """Analyze any template index into generic routing/folder/UI coverage facts."""
    try:
        template_index = load_json_mapping(index)
        analysis = analyze_template_index(template_index, label=label)
        output_path = write_json_mapping(analysis, output)
    except (OSError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    summary = analysis["summary"]
    console.print(f"[green]Wrote template analysis: {output_path}[/green]")
    console.print(
        f"[cyan]{summary['track_count']} tracks; "
        f"{summary['signalpath_group_count']} signalpath groups; "
        f"confidence={summary['confidence']['level']} ({summary['confidence']['score']}).[/cyan]"
    )


@preset_app.command("parse-ui-dump")
def preset_parse_ui_dump(
    inputs: list[Path] = typer.Argument(..., help="Saved Pro Tools UI text dump page(s)."),
    output: Path = typer.Option(..., "--output", "-o", help="UI capture JSON path to write."),
    label: str = typer.Option("current", help="Template/session label."),
) -> None:
    """Parse saved Pro Tools UI text dump pages into a UI capture JSON."""
    try:
        captures = [parse_ui_dump_file(path, label=label) for path in inputs]
        capture = captures[0] if len(captures) == 1 else combine_ui_captures(captures, label=label)
        output_path = write_json_mapping(capture, output)
    except (OSError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    observation_count = len(capture.get("observations", []))
    page_count = (capture.get("scope") or {}).get("page_count", len(inputs))
    console.print(f"[green]Wrote UI capture: {output_path}[/green]")
    console.print(f"[cyan]{observation_count} observations from {page_count} page(s).[/cyan]")


@preset_app.command("dump-ui")
def preset_dump_ui(
    output: Path = typer.Option(..., "--output", "-o", help="Raw Pro Tools UI text dump path."),
    parsed_output: Optional[Path] = typer.Option(None, "--parsed-output", help="Optional parsed UI capture JSON path."),
    label: str = typer.Option("current", help="Template/session label for parsed output."),
    process_name: str = typer.Option("Pro Tools", help="macOS process name."),
    window_name: Optional[str] = typer.Option(None, help="Optional Pro Tools window name substring, e.g. Edit."),
    max_depth: int = typer.Option(7, min=0, max=12, help="Accessibility tree recursion depth."),
    timeout: float = typer.Option(30.0, help="UI dump timeout in seconds."),
    scope: str = typer.Option(
        "track-headers",
        help="Dump scope: track-headers for I/O/object fields, or full-window for raw AX tree.",
    ),
) -> None:
    """Capture a read-only macOS Accessibility dump of the Pro Tools UI."""
    try:
        text = capture_accessibility_dump(
            process_name=process_name,
            window_name=window_name,
            max_depth=max_depth,
            timeout_seconds=timeout,
            scope=scope,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
        parsed_path = None
        if parsed_output is not None:
            capture = parse_ui_dump(text, label=label, source=str(output))
            parsed_path = write_json_mapping(capture, parsed_output)
    except (OSError, ProToolsUICaptureError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    line_count = len(text.splitlines())
    console.print(f"[green]Wrote Pro Tools UI dump: {output}[/green]")
    console.print(f"[cyan]{line_count} accessibility lines captured.[/cyan]")
    if parsed_path is not None:
        console.print(f"[green]Wrote parsed UI capture: {parsed_path}[/green]")


@preset_app.command("crawl-ui")
def preset_crawl_ui(
    output: Path = typer.Option(..., "--output", "-o", help="Combined UI crawl JSON path."),
    expected_index: Optional[Path] = typer.Option(None, "--expected-index", help="Optional template index JSON for coverage."),
    label: str = typer.Option("current", help="Template/session label."),
    process_name: str = typer.Option("Pro Tools", help="macOS process name."),
    window_name: Optional[str] = typer.Option("Edit", help="Optional Pro Tools window name substring."),
    scope: str = typer.Option("track-headers", help="Capture scope for each page."),
    timeout: float = typer.Option(20.0, help="Per-page capture and scroll timeout in seconds."),
    max_pages: int = typer.Option(12, min=1, help="Maximum UI pages to crawl."),
    stop_after_stale_pages: int = typer.Option(2, min=1, help="Stop after this many pages with no new tracks."),
) -> None:
    """Crawl Pro Tools UI pages and write a combined UI capture with coverage."""
    try:
        expected_tracks: list[str] = []
        if expected_index is not None:
            index_data = load_json_mapping(expected_index)
            tracks = index_data.get("tracks")
            if not isinstance(tracks, list):
                raise TemplateIndexError("Expected index must include a 'tracks' list.")
            expected_tracks = [
                str(track.get("name")).strip()
                for track in tracks
                if isinstance(track, dict) and str(track.get("name", "")).strip()
            ]
        capture = capture_accessibility_pages(
            label=label,
            expected_tracks=expected_tracks,
            process_name=process_name,
            window_name=window_name,
            scope=scope,
            timeout_seconds=timeout,
            max_pages=max_pages,
            stop_after_stale_pages=stop_after_stale_pages,
        )
        output_path = write_json_mapping(capture, output)
    except (OSError, ProToolsUICaptureError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    coverage = capture.get("coverage") if isinstance(capture.get("coverage"), dict) else {}
    scope_data = capture.get("scope") if isinstance(capture.get("scope"), dict) else {}
    console.print(f"[green]Wrote UI crawl: {output_path}[/green]")
    console.print(
        f"[cyan]{coverage.get('captured_track_count', 0)} captured tracks; "
        f"{coverage.get('missing_expected_track_count', 0)} expected tracks missing; "
        f"stop={scope_data.get('stop_reason')}.[/cyan]"
    )


@preset_app.command("ax-dump")
def preset_ax_dump(
    output: Path = typer.Option(..., "--output", "-o", help="Swift AX UI capture JSON path."),
    label: str = typer.Option("current", help="Template/session label."),
    process_name: str = typer.Option("Pro Tools", help="macOS process name."),
    window_name: str = typer.Option("Edit", help="Pro Tools window name substring."),
    max_headers: int = typer.Option(256, min=1, help="Maximum Pro Tools track headers to scan."),
    expand_closed_folders: bool = typer.Option(
        False,
        "--expand-closed-folders",
        help="Expand closed folders from the Pro Tools Track List before capture.",
    ),
    helper: Path = typer.Option(Path("scripts/protools_ax_dump.swift"), help="Swift AX helper path."),
    timeout: float = typer.Option(30.0, help="Swift AX helper timeout in seconds."),
) -> None:
    """Capture Pro Tools track I/O and object fields with the local Swift AX helper."""
    try:
        capture = capture_swift_ax_dump(
            label=label,
            process_name=process_name,
            window_name=window_name,
            max_headers=max_headers,
            expand_closed_folders=expand_closed_folders,
            helper_path=helper,
            timeout_seconds=timeout,
        )
        output_path = write_json_mapping(capture, output)
    except (OSError, ProToolsUICaptureError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    observations = capture.get("observations") if isinstance(capture.get("observations"), list) else []
    diagnostics = capture.get("diagnostics") if isinstance(capture.get("diagnostics"), dict) else {}
    console.print(f"[green]Wrote Swift AX capture: {output_path}[/green]")
    console.print(
        f"[cyan]{len(observations)} observations; "
        f"visited_headers={diagnostics.get('visited_headers', '-')}; "
        f"window={diagnostics.get('window', '-')}.[/cyan]"
    )


@preset_app.command("index-current")
def preset_index_current(
    output: Path = typer.Option(..., "--output", "-o", help="Template index JSON path to write."),
    label: str = typer.Option("current", help="Human label for the open template/session."),
    timeout: float = typer.Option(15.0, help="Per-command timeout in seconds."),
    host: str = typer.Option("localhost", help="PTSL gRPC host."),
    port: int = typer.Option(31416, help="PTSL gRPC port."),
) -> None:
    """Read a safe, read-only index of the currently open Pro Tools session."""
    client = PtClient(host=host, port=port, timeout_seconds=timeout)
    try:
        index = read_current_template_index(client, label=label)
        output_path = write_json_mapping(index, output)
    except (TemplateIndexError, PtError, OSError) as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc

    summary = index["summary"]
    console.print(f"[green]Wrote template index: {output_path}[/green]")
    console.print(
        f"[cyan]{summary['track_count']} tracks; "
        f"{summary['audio_clip_slot_count']} audio clip slots; "
        f"{summary['pending_receiver_count']} receiver tracks.[/cyan]"
    )


@preset_app.command("analyze-current")
def preset_analyze_current(
    output: Path = typer.Option(..., "--output", "-o", help="Template analysis JSON path to write."),
    index_output: Optional[Path] = typer.Option(None, "--index-output", help="Optional raw template index JSON path."),
    label: str = typer.Option("current", help="Human label for the open template/session."),
    timeout: float = typer.Option(15.0, help="Per-command timeout in seconds."),
    host: str = typer.Option("localhost", help="PTSL gRPC host."),
    port: int = typer.Option(31416, help="PTSL gRPC port."),
) -> None:
    """Read and analyze the currently open Pro Tools session without template-specific rules."""
    client = PtClient(host=host, port=port, timeout_seconds=timeout)
    try:
        index = read_current_template_index(client, label=label)
        if index_output is not None:
            write_json_mapping(index, index_output)
        analysis = analyze_template_index(index, label=label)
        output_path = write_json_mapping(analysis, output)
    except (TemplateIndexError, PtError, OSError) as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc

    summary = analysis["summary"]
    console.print(f"[green]Wrote template analysis: {output_path}[/green]")
    console.print(
        f"[cyan]{summary['track_count']} tracks; "
        f"{summary['signalpath_group_count']} signalpath groups; "
        f"confidence={summary['confidence']['level']} ({summary['confidence']['score']}).[/cyan]"
    )


@preset_app.command("plan-imports")
def preset_plan_imports(
    template_index: Path = typer.Argument(..., help="Merged template index JSON path."),
    audio_paths: list[Path] = typer.Argument(..., help="Audio files to place into the template."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Optional import plan JSON path."),
) -> None:
    """Plan where source audio should land in a captured template without changing Pro Tools."""
    try:
        index = load_json_mapping(template_index)
        audio_files = [classify_audio_file(path) for path in audio_paths]
        plan = plan_template_imports(index, audio_files)
        data = template_import_plan_to_dict(plan)
        data["route_quality"] = _route_quality_report(data)
        if output is not None:
            output_path = write_json_mapping(data, output)
            console.print(f"[green]Wrote template import plan: {output_path}[/green]")
        else:
            console.print(json.dumps(data, indent=2, ensure_ascii=False))
    except (OSError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    summary = data["summary"]
    console.print(
        f"[cyan]{summary['import_count']} imports planned; "
        f"{summary['existing_track_count']} existing tracks; "
        f"{summary['create_track_count']} new tracks.[/cyan]"
    )
    route_quality = data["route_quality"]["summary"]
    console.print(
        f"[cyan]Default routes: {route_quality['default_route_count']} "
        f"({route_quality['default_route_ratio']:.2%}).[/cyan]"
    )


@preset_app.command("apply-import-plan")
def preset_apply_import_plan(
    plan_json: Path = typer.Argument(..., help="Template import plan JSON path."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Optional apply result JSON path."),
    create_tracks_only: bool = typer.Option(
        False,
        "--create-tracks-only",
        help="Apply only create-and-route audio track actions from the plan.",
    ),
    import_audio: bool = typer.Option(
        False,
        "--import-audio",
        help="After resolving import targets, import audio files and spot clips to their tracks.",
    ),
    audio_media_mode: str = typer.Option(
        "copy",
        "--audio-media-mode",
        help="Audio media handling mode for Pro Tools import: copy or add.",
    ),
    strip_silence: bool = typer.Option(
        False,
        "--strip-silence",
        help="After importing audio, run MixPrep strip-silence analysis/fade cleanup on imported targets.",
    ),
    allow_default_routing: bool = typer.Option(
        False,
        "--allow-default-routing",
        help="Allow mutating Pro Tools even when the plan still contains broad default routes.",
    ),
    apply_pan: bool = typer.Option(
        True,
        "--apply-pan/--skip-pan",
        help="Apply planned pan values through the local macOS Accessibility helper after track creation.",
    ),
    timeout: float = typer.Option(10.0, help="Connection timeout in seconds."),
    host: str = typer.Option("localhost", help="PTSL gRPC host."),
    port: int = typer.Option(31416, help="PTSL gRPC port."),
) -> None:
    """Apply a template import plan to create/route tracks and optionally import audio."""
    if strip_silence and not import_audio:
        console.print("[red]--strip-silence requires --import-audio.[/red]")
        raise typer.Exit(code=2)
    if not create_tracks_only and not import_audio:
        console.print("[red]Refusing to mutate Pro Tools without --create-tracks-only or --import-audio.[/red]")
        raise typer.Exit(code=2)
    media_mode = audio_media_mode.lower().strip()
    if media_mode not in {"copy", "add"}:
        console.print("[red]--audio-media-mode must be 'copy' or 'add'.[/red]")
        raise typer.Exit(code=2)

    try:
        plan_data = load_json_mapping(plan_json)
        route_quality = _route_quality_report(plan_data)
        if route_quality["summary"]["default_route_count"] and not allow_default_routing:
            console.print("[red]Plan still contains broad default routes; refusing to mutate Pro Tools.[/red]")
            console.print("[yellow]Regenerate/fix the plan or rerun with --allow-default-routing.[/yellow]")
            raise typer.Exit(code=3)
        client = PtClient(host=host, port=port, timeout_seconds=timeout)
        result = apply_create_tracks_from_import_plan(
            client,
            plan_data,
            include_existing_import_targets=import_audio,
        )
        data = template_import_apply_result_to_dict(result)
        data["output_route_apply"] = _apply_output_routes_for_created_tracks(result.created_tracks, timeout=timeout)
        if apply_pan:
            data["pan_apply"] = _apply_pan_for_created_tracks(result.created_tracks, timeout=timeout)
        if import_audio:
            audio_result = import_audio_to_tracks(client, result.import_tracks, audio_media_mode=media_mode)
            data["audio_import"] = {
                "summary": {
                    "imported_count": len(audio_result.imported),
                    "spotted_count": audio_result.spotted_count,
                },
                "audio_media_mode": media_mode,
                "imported": [
                    {
                        "source_path": str(item.source_path),
                        "track_id": item.track_id,
                        "track_name": item.track_name,
                        "clip_id": item.clip_id,
                        "clip_ids": list(item.clip_ids),
                    }
                    for item in audio_result.imported
                ],
            }
            if strip_silence:
                strip_result = strip_silence_on_imports(client, audio_result.imported)
                data["strip_silence"] = {
                    "summary": {
                        "track_count": len(strip_result.reports),
                        "before_count": strip_result.before_count,
                        "after_count": strip_result.after_count,
                        "threshold_db": strip_result.threshold_db,
                        "fade_ms": strip_result.fade_ms,
                        "min_clip_ms": strip_result.min_clip_ms,
                    },
                    "reports": [
                        {
                            "track_id": report.track_id,
                            "track_name": report.track_name,
                            "source_path": str(report.source_path),
                            "before_count": report.before_count,
                            "after_count": report.after_count,
                            "regions": [
                                {
                                    "start_seconds": region.start_seconds,
                                    "end_seconds": region.end_seconds,
                                }
                                for region in report.regions
                            ],
                        }
                        for report in strip_result.reports
                    ],
                }
        if output is not None:
            output_path = write_json_mapping(data, output)
            console.print(f"[green]Wrote template import apply result: {output_path}[/green]")
        else:
            console.print(json.dumps(data, indent=2, ensure_ascii=False))
    except (OSError, TemplateIndexError, PtError) as exc:
        _print_pt_error(exc) if isinstance(exc, PtError) else console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    summary = data["summary"]
    console.print(
        f"[cyan]Created {summary['created_track_count']} tracks; "
        f"skipped {summary['skipped_existing_count']} existing-track items; "
        f"skipped {summary['skipped_unroutable_count']} unroutable items.[/cyan]"
    )
    if import_audio:
        audio_summary = data["audio_import"]["summary"]
        console.print(
            f"[cyan]Imported {audio_summary['imported_count']} audio files; "
            f"spotted {audio_summary['spotted_count']} clips.[/cyan]"
        )


@preset_app.command("prepare-import")
def preset_prepare_import(
    audio_dir: Path = typer.Option(..., "--audio-dir", help="Directory containing source audio files."),
    work_dir: Path = typer.Option(..., "--work-dir", help="Directory for audio staging and workflow reports."),
    preset: str = typer.Option("pop", help="Classification preset key: pop, classical, or atmos."),
    label: str = typer.Option("current", help="Template/session label for the freshly read index."),
    content_recognition: bool = typer.Option(True, "--content-recognition/--filename-only", help="Run audio content recognition."),
    analysis_mode: str = typer.Option("fast", help="Content analysis mode: full or fast."),
    audio_media_mode: str = typer.Option(
        "copy",
        "--audio-media-mode",
        help="Audio media handling mode: copy stages renamed files; add references original files in place.",
    ),
    dry_run: bool = typer.Option(True, "--dry-run/--execute", help="Plan only by default; use --execute to mutate Pro Tools."),
    allow_default_routing: bool = typer.Option(
        False,
        "--allow-default-routing",
        help="Allow mutating Pro Tools even when the plan still falls back to broad default routes.",
    ),
    strip_silence: bool = typer.Option(True, "--strip-silence/--no-strip-silence", help="Run strip-silence after import."),
    apply_pan: bool = typer.Option(
        True,
        "--apply-pan/--skip-pan",
        help="Apply planned pan values through the local macOS Accessibility helper after track creation.",
    ),
    expected_sample_rate: int = typer.Option(
        EXPECTED_SESSION_SAMPLE_RATE,
        "--expected-sample-rate",
        help="Required Pro Tools session sample rate before import.",
    ),
    expected_bit_depth: int = typer.Option(
        EXPECTED_SESSION_BIT_DEPTH,
        "--expected-bit-depth",
        help="Required Pro Tools session bit depth before import.",
    ),
    allow_format_mismatch: bool = typer.Option(
        False,
        "--allow-format-mismatch",
        help="Allow mutating Pro Tools even when the active session is not the expected audio format.",
    ),
    max_total_tracks: int = typer.Option(
        512,
        "--max-total-tracks",
        help="Refuse to execute when template tracks plus planned new tracks exceed this value. Use 0 to disable.",
    ),
    timeout: float = typer.Option(30.0, help="PTSL connection timeout in seconds."),
    host: str = typer.Option("localhost", help="PTSL gRPC host."),
    port: int = typer.Option(31416, help="PTSL gRPC port."),
) -> None:
    """Run the complete template-backed import workflow from the active Pro Tools template."""
    preset_key = preset.lower()
    media_mode = audio_media_mode.lower().strip()
    if media_mode not in {"copy", "add"}:
        console.print("[red]--audio-media-mode must be 'copy' or 'add'.[/red]")
        raise typer.Exit(code=2)
    work_dir.mkdir(parents=True, exist_ok=True)
    copied_audio_dir = work_dir / "copied_audio"
    organized_audio_dir = work_dir / "organized_audio"
    if media_mode == "copy":
        _reset_prepare_import_audio_dirs(copied_audio_dir, organized_audio_dir)

    try:
        structured_preset = load_mixprep_preset(Path("presets") / f"{preset_key}.yaml")
        if media_mode == "copy":
            copied_paths = _copy_audio_tree(audio_dir, copied_audio_dir)
            classification_root = copied_audio_dir
        else:
            copied_paths = _audio_source_paths(audio_dir)
            classification_root = Path(audio_dir).expanduser()
        client = PtClient(host=host, port=port, timeout_seconds=timeout)
        session_format = validate_session_audio_format(
            client,
            expected_sample_rate=expected_sample_rate,
            expected_bit_depth=expected_bit_depth,
        )

        index = read_current_template_index(client, label=label)
        index_path = write_json_mapping(index, work_dir / "template_index.json")

        classified = classify_audio_files(
            classification_root,
            structured_preset.classification_rules,
            track_templates=structured_preset.track_templates,
            audio_content_classifier=AudioContentClassifier(analysis_mode=analysis_mode) if content_recognition else None,
        )
        if media_mode == "copy":
            renamed = rename_classified_files(classified)
            renamed_classified = _remap_classified_paths(classified, renamed)
            organized = organize_classified_files(renamed_classified, root=organized_audio_dir)
            organized_mapping = {path.name: path for paths in organized.values() for path in paths}
            organized_classified = _remap_classified_paths_by_name(renamed_classified, organized_mapping)
        else:
            organized = _virtual_organized_audio(classified)
            organized_classified = list(classified)

        classification_data = _classification_report(organized_classified, copied_paths=copied_paths, organized=organized)
        classification_path = write_json_mapping(classification_data, work_dir / "classification.json")

        plan = plan_template_imports(index, organized_classified)
        plan_data = template_import_plan_to_dict(plan)
        plan_data["route_quality"] = _route_quality_report(plan_data)
        plan_path = write_json_mapping(plan_data, work_dir / "template_import_plan.json")

        workflow_data: dict[str, Any] = {
            "summary": {
                "preset": preset_key,
                "dry_run": dry_run,
                "audio_media_mode": media_mode,
                "copied_audio_count": len(copied_paths),
                "classified_audio_count": len(organized_classified),
                "template_track_count": index.get("summary", {}).get("track_count"),
                "import_count": plan_data.get("summary", {}).get("import_count"),
                "default_route_count": plan_data["route_quality"]["summary"]["default_route_count"],
                "default_route_ratio": plan_data["route_quality"]["summary"]["default_route_ratio"],
            },
            "artifacts": {
                "template_index": str(index_path),
                "classification": str(classification_path),
                "template_import_plan": str(plan_path),
            },
            "session_format": session_format.to_dict(),
        }

        default_route_count = int(plan_data["route_quality"]["summary"]["default_route_count"])
        template_track_count = int(index.get("summary", {}).get("track_count") or 0)
        planned_create_count = int(plan_data.get("summary", {}).get("create_track_count") or 0)
        planned_total_track_count = template_track_count + planned_create_count
        workflow_data["summary"]["planned_create_track_count"] = planned_create_count
        workflow_data["summary"]["planned_total_track_count"] = planned_total_track_count
        if dry_run:
            workflow_data["status"] = "planned" if session_format.ok else "planned_format_mismatch"
        elif not session_format.ok and not allow_format_mismatch:
            workflow_data["status"] = "blocked_format_mismatch"
            workflow_data["error"] = (
                "Active Pro Tools session must be "
                f"{format_session_audio_requirement(expected_sample_rate, expected_bit_depth)} before import. "
                f"Observed sample_rate={session_format.sample_rate or 'unknown'}, "
                f"bit_depth={session_format.bit_depth or 'unknown'}."
            )
            write_json_mapping(workflow_data, work_dir / "workflow_report.json")
            console.print(f"[red]{workflow_data['error']}[/red]")
            raise typer.Exit(code=4)
        elif default_route_count and not allow_default_routing:
            workflow_data["status"] = "blocked_default_routing"
            workflow_data["error"] = (
                "Plan still contains broad default routes. Review route_quality.default_route_items "
                "or rerun with --allow-default-routing."
            )
            write_json_mapping(workflow_data, work_dir / "workflow_report.json")
            console.print("[red]Plan still contains broad default routes; refusing to mutate Pro Tools.[/red]")
            console.print(f"[yellow]Review: {plan_path}[/yellow]")
            raise typer.Exit(code=3)
        elif max_total_tracks > 0 and planned_total_track_count > max_total_tracks:
            workflow_data["status"] = "blocked_track_capacity"
            workflow_data["error"] = (
                f"Plan would create {planned_create_count} new tracks on top of {template_track_count} existing "
                f"tracks ({planned_total_track_count} total), exceeding the configured limit of {max_total_tracks}."
            )
            write_json_mapping(workflow_data, work_dir / "workflow_report.json")
            console.print(f"[red]{workflow_data['error']}[/red]")
            raise typer.Exit(code=5)
        else:
            apply_result = apply_create_tracks_from_import_plan(client, plan_data, include_existing_import_targets=True)
            apply_data = template_import_apply_result_to_dict(apply_result)
            apply_data["output_route_apply"] = _apply_output_routes_for_created_tracks(
                apply_result.created_tracks,
                timeout=timeout,
            )
            if apply_pan:
                apply_data["pan_apply"] = _apply_pan_for_created_tracks(apply_result.created_tracks, timeout=timeout)
            audio_result = import_audio_to_tracks(client, apply_result.import_tracks)
            apply_data["audio_import"] = _audio_import_report(audio_result.imported, audio_result.spotted_count)
            if strip_silence:
                strip_result = strip_silence_on_imports(client, audio_result.imported)
                apply_data["strip_silence"] = _strip_silence_report(strip_result)
            apply_path = write_json_mapping(apply_data, work_dir / "apply_import_result.json")
            workflow_data["status"] = "completed"
            workflow_data["artifacts"]["apply_import_result"] = str(apply_path)
            workflow_data["summary"]["imported_count"] = len(audio_result.imported)
            workflow_data["summary"]["spotted_count"] = audio_result.spotted_count

        report_path = write_json_mapping(workflow_data, work_dir / "workflow_report.json")
    except (ConfigError, OSError, TemplateIndexError, PtError) as exc:
        _print_pt_error(exc) if isinstance(exc, PtError) else console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    route_quality = plan_data["route_quality"]["summary"]
    console.print(f"[green]Wrote workflow report: {report_path}[/green]")
    console.print(
        f"[cyan]{workflow_data['summary']['classified_audio_count']} files classified; "
        f"{workflow_data['summary']['import_count']} imports planned; "
        f"default routes={route_quality['default_route_count']} "
        f"({route_quality['default_route_ratio']:.2%}).[/cyan]"
    )
    if dry_run:
        console.print("[yellow]Dry run only; no Pro Tools changes were made.[/yellow]")


@preset_app.command("route-gaps")
def preset_route_gaps(
    plan_json: Path = typer.Argument(..., help="Template import plan JSON path."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Optional route gaps JSON path."),
) -> None:
    """Report plan items that need UI-assisted route resolution."""
    try:
        plan_data = load_json_mapping(plan_json)
        data = unresolved_route_gaps(plan_data)
        if output is not None:
            output_path = write_json_mapping(data, output)
            console.print(f"[green]Wrote route gaps report: {output_path}[/green]")
        else:
            console.print(json.dumps(data, indent=2, ensure_ascii=False))
    except (OSError, TemplateIndexError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    count = data["summary"]["unresolved_route_count"]
    console.print(f"[cyan]{count} routes require UI-assisted resolution.[/cyan]")


@stems_app.command("plan")
def stems_plan(
    preset: str = typer.Option("pop", help="Template preset key: pop, classical, or atmos."),
) -> None:
    """List planned stem groups from a preset."""
    try:
        structured_preset = load_export_preset(preset)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    for group in define_stem_groups(structured_preset):
        console.print(
            f"{group.key}\t{group.name}\t{group.destination_track or '-'}\t"
            f"{group.expected_format or '-'}\t{len(group.tracks)} tracks"
        )


@export_app.command("stems")
def export_stems(
    preset: str = typer.Option("pop", help="Template preset key: pop, classical, or atmos."),
    output_dir: Path = typer.Option(Path("."), help="Planned output directory."),
    timeout: float = typer.Option(5.0, help="Connection timeout in seconds."),
    dry_run: bool = typer.Option(True, "--dry-run/--execute", help="Plan only by default; real bounce is not implemented."),
) -> None:
    """Plan and report stem export operations."""
    if not dry_run:
        console.print("[yellow]Real Pro Tools stem bounce is not implemented yet; producing a dry-run plan.[/yellow]")
    try:
        structured_preset = load_export_preset(preset)
        client = PtClient(timeout_seconds=timeout)
        plan = plan_stem_export(client, structured_preset, output_dir=output_dir, dry_run=True)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    except (StemExportError, PtError) as exc:
        _print_pt_error(exc)
        raise typer.Exit(code=1) from exc

    console.print(json.dumps(plan.report_dict(), indent=2, ensure_ascii=False))


def _copy_audio_tree(source_dir: Path, destination_dir: Path) -> tuple[Path, ...]:
    source = Path(source_dir).expanduser()
    if not source.exists():
        raise FileNotFoundError(f"Audio directory not found: {source}")
    if not source.is_dir():
        raise NotADirectoryError(f"Audio path is not a directory: {source}")
    destination_dir.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    reserved: set[Path] = set()
    for path in sorted(source.rglob("*")):
        if not is_supported_audio_path(path):
            continue
        relative = path.relative_to(source)
        destination = _unique_copy_destination(destination_dir / relative, reserved)
        reserved.add(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        copied.append(destination)
    return tuple(copied)


def _audio_source_paths(source_dir: Path) -> tuple[Path, ...]:
    source = Path(source_dir).expanduser()
    if not source.exists():
        raise FileNotFoundError(f"Audio directory not found: {source}")
    if not source.is_dir():
        raise NotADirectoryError(f"Audio path is not a directory: {source}")
    return tuple(path for path in sorted(source.rglob("*")) if is_supported_audio_path(path))


def _virtual_organized_audio(classified: Sequence[ClassifiedAudioFile]) -> dict[str, list[Path]]:
    organized: dict[str, list[Path]] = {"Drums": [], "Vocals": [], "Instruments": [], "Other": []}
    for audio_file in classified:
        role = str(audio_file.detected_role or "").lower()
        if role in {"drums", "kick", "snare", "tom", "hihat", "overheads", "room"} or "drum" in role:
            folder = "Drums"
        elif "vocal" in role or role in {"lead_vocal", "backing_vocal", "vocals"}:
            folder = "Vocals"
        elif role in {"unknown", "other", ""}:
            folder = "Other"
        else:
            folder = "Instruments"
        organized.setdefault(folder, []).append(Path(audio_file.path))
    return organized


def _template_import_payloads(template_path: Path) -> list[dict[str, Any]]:
    base_session_data: dict[str, Any] = {
        "audio_options": "CopyFromSourceAudio",
        "audio_handle_size": 0,
        "match_options": "MT_ImportAsNewTrack",
        "playlist_options": "ImportReplaceExistingPlaylists",
        "timecode_mapping_units": "MaintainAbsoluteTimeCodeValues",
        "timecode_mapping_start_time": "0",
        "adjust_session_start_time_to_match_source": False,
    }
    track_variants: list[dict[str, Any] | None] = [
        {
            "clip_gain": False,
            "clips_and_media": False,
            "volume_automation": False,
        },
        None,
        {
            "clip_gain": True,
            "clips_and_media": True,
            "volume_automation": True,
        },
    ]
    import_types: list[Any] = ["Session", "IType_Session", 1]
    audio_variants: list[dict[str, Any]] = [
        {
            "audio_operations": "AOperations_AddAudio",
            "destination_path": "",
            "location_data": {
                "location": {
                    "location": "0",
                    "time_type": "TLType_Seconds",
                },
            },
        },
        {
            "audio_operations": "AOperations_AddAudio",
            "destination_path": "",
            "location_data": {
                "location_type": "Start",
                "location_value": "0",
            },
        },
    ]
    payloads: list[dict[str, Any]] = []
    for import_type in import_types:
        for track_data in track_variants:
            for audio_data in audio_variants:
                session_data = dict(base_session_data)
                if track_data is not None:
                    session_data["track_data_to_import"] = dict(track_data)
                payloads.append(
                    {
                        "session_path": str(template_path),
                        "import_type": import_type,
                        "session_data": session_data,
                        "audio_data": dict(audio_data),
                    }
                )
    return payloads


def _unique_copy_destination(path: Path, reserved: set[Path]) -> Path:
    if path not in reserved and not path.exists():
        return path
    counter = 2
    while True:
        candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
        if candidate not in reserved and not candidate.exists():
            return candidate
        counter += 1


def _reset_prepare_import_audio_dirs(*directories: Path) -> None:
    """Clear MixPrep-owned transient audio folders before building a fresh plan."""
    for directory in directories:
        if directory.exists():
            shutil.rmtree(directory)
        directory.mkdir(parents=True, exist_ok=True)


def _remap_classified_paths(
    classified: Sequence[ClassifiedAudioFile],
    mapping: Mapping[Path, Path],
) -> list[ClassifiedAudioFile]:
    return [
        ClassifiedAudioFile(
            path=Path(mapping.get(Path(item.path), item.path)),
            channel_count=item.channel_count,
            duration_seconds=item.duration_seconds,
            detected_role=item.detected_role,
            target_track=item.target_track,
            confidence=item.confidence,
            classifier_source=item.classifier_source,
            detected_detail=item.detected_detail,
        )
        for item in classified
    ]


def _remap_classified_paths_by_name(
    classified: Sequence[ClassifiedAudioFile],
    mapping: Mapping[str, Path],
) -> list[ClassifiedAudioFile]:
    return [
        ClassifiedAudioFile(
            path=Path(mapping.get(Path(item.path).name, item.path)),
            channel_count=item.channel_count,
            duration_seconds=item.duration_seconds,
            detected_role=item.detected_role,
            target_track=item.target_track,
            confidence=item.confidence,
            classifier_source=item.classifier_source,
            detected_detail=item.detected_detail,
        )
        for item in classified
    ]


def _classification_report(
    classified: Sequence[ClassifiedAudioFile],
    *,
    copied_paths: Sequence[Path],
    organized: Mapping[str, Sequence[Path]],
) -> dict[str, Any]:
    return {
        "summary": {
            "copied_count": len(copied_paths),
            "classified_count": len(classified),
            "organized_counts": {folder: len(paths) for folder, paths in organized.items()},
        },
        "files": [
            {
                "path": str(item.path),
                "name": item.path.name,
                "channel_count": item.channel_count,
                "duration_seconds": item.duration_seconds,
                "role": item.detected_role,
                "detail": item.detected_detail,
                "target_track": item.target_track,
                "confidence": item.confidence,
                "classifier_source": item.classifier_source,
            }
            for item in classified
        ],
    }


def _route_quality_report(plan_data: Mapping[str, Any]) -> dict[str, Any]:
    imports = plan_data.get("imports")
    if not isinstance(imports, Sequence) or isinstance(imports, (str, bytes)):
        imports = []
    default_sources = {"global_instrumental_stem", "global_classical_music_stem", "global_atmos_bed"}
    default_items: list[dict[str, Any]] = []
    for index, item in enumerate(imports):
        if not isinstance(item, Mapping):
            continue
        if _string(item.get("route_signalpath_source")) not in default_sources:
            continue
        default_items.append(
            {
                "index": index,
                "source_path": _string(item.get("source_path")),
                "detected_role": _string(item.get("detected_role")),
                "target_folder_name": _string(item.get("target_folder_name")),
                "route_reference_track_name": _string(item.get("route_reference_track_name")),
                "route_signalpath_source": _string(item.get("route_signalpath_source")),
                "reasons": list(item.get("reasons", [])) if isinstance(item.get("reasons"), list) else [],
            }
        )
    total = len(imports)
    return {
        "summary": {
            "import_count": total,
            "default_route_count": len(default_items),
            "default_route_ratio": (len(default_items) / total) if total else 0.0,
        },
        "default_route_items": default_items,
    }


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _apply_pan_for_created_tracks(created_tracks: Sequence[Any], *, timeout: float) -> dict[str, Any]:
    assignments = [
        {"track_name": item.track_name, "pan_position": item.pan_position}
        for item in created_tracks
        if getattr(item, "pan_position", None) is not None
    ]
    if not assignments:
        return {
            "summary": {"requested_count": 0, "applied_count": 0, "failed_count": 0},
            "applications": [],
        }
    try:
        return apply_swift_ax_pan_assignments(assignments, timeout_seconds=max(timeout, 30.0))
    except ProToolsUICaptureError as exc:
        return {
            "summary": {
                "requested_count": len(assignments),
                "applied_count": 0,
                "failed_count": len(assignments),
            },
            "applications": [],
            "error": str(exc),
        }


def _apply_output_routes_for_created_tracks(created_tracks: Sequence[Any], *, timeout: float) -> dict[str, Any]:
    assignments = [
        {
            "track_name": item.track_name,
            "output_name": item.route_reference_track_name,
            "route_mode": _output_route_mode_for_created_track(item),
        }
        for item in created_tracks
        if getattr(item, "route_signalpath_source", None) in {"ui_main_aux_input_bus", "ui_named_output_bus"}
        and getattr(item, "route_reference_track_name", None)
    ]
    if not assignments:
        return {
            "summary": {"requested_count": 0, "applied_count": 0, "failed_count": 0},
            "applications": [],
        }
    try:
        return apply_swift_ax_output_assignments(assignments, timeout_seconds=max(timeout, 30.0))
    except ProToolsUICaptureError as exc:
        return {
            "summary": {
                "requested_count": len(assignments),
                "applied_count": 0,
                "failed_count": len(assignments),
            },
            "applications": [],
            "error": str(exc),
        }


def _output_route_mode_for_created_track(item: Any) -> str:
    if getattr(item, "route_signalpath_source", None) == "ui_named_output_bus":
        return "track"
    return "output"


def _audio_import_report(imported: Sequence[ImportedAudio], spotted_count: int) -> dict[str, Any]:
    return {
        "summary": {
            "imported_count": len(imported),
            "spotted_count": spotted_count,
        },
        "imported": [
            {
                "source_path": str(item.source_path),
                "track_id": item.track_id,
                "track_name": item.track_name,
                "clip_id": item.clip_id,
                "clip_ids": list(item.clip_ids),
            }
            for item in imported
        ],
    }


def _strip_silence_report(strip_result: Any) -> dict[str, Any]:
    return {
        "summary": {
            "track_count": len(strip_result.reports),
            "before_count": strip_result.before_count,
            "after_count": strip_result.after_count,
            "threshold_db": strip_result.threshold_db,
            "fade_ms": strip_result.fade_ms,
            "min_clip_ms": strip_result.min_clip_ms,
        },
        "reports": [
            {
                "track_id": report.track_id,
                "track_name": report.track_name,
                "source_path": str(report.source_path),
                "before_count": report.before_count,
                "after_count": report.after_count,
                "regions": [
                    {"start_seconds": region.start_seconds, "end_seconds": region.end_seconds}
                    for region in report.regions
                ],
            }
            for report in strip_result.reports
        ],
    }


def _build_tracks_resilient(
    client: PtClient,
    template,
    audio_files: Sequence[ClassifiedAudioFile],
) -> tuple[ImportTrack, ...]:
    created: list[ImportTrack] = []
    for audio_file in audio_files:
        try:
            result: BuildTracksResult = build_import_tracks(client, template, [audio_file])
        except PtError as exc:
            console.print(f"[yellow]Track creation failed for {audio_file.path.name}: {exc}[/yellow]")
            continue
        created.extend(result.import_tracks)
    return tuple(created)


def _import_audio_resilient(
    client: PtClient,
    import_tracks: Sequence[ImportTrack],
) -> tuple[ImportedAudio, ...]:
    imported: list[ImportedAudio] = []
    for track in import_tracks:
        try:
            result = import_audio_to_tracks(client, [track])
        except PtError as exc:
            console.print(f"[yellow]Import failed for {track.source_path.name}: {exc}[/yellow]")
            continue
        imported.extend(result.imported)
    return tuple(imported)


def _print_dry_run(template, audio_files: Sequence[ClassifiedAudioFile]) -> None:
    console.print(f"[cyan]Dry run for preset '{template.key}'. No session changes will be made.[/cyan]")
    console.print("Classification results:")
    for item in audio_files:
        console.print(
            f"  {item.path.name}: role={item.detected_role}, target={item.target_track}, "
            f"format={item.channel_format}, confidence={item.confidence}"
        )
    console.print("Planned track layout:")
    for item in audio_files:
        role = item.detected_role.replace(" ", "_").lower() or "audio"
        console.print(f"  MP_{role}_{item.path.stem[:100]} ({item.channel_format})")
    console.print("Routing assignments:")
    for role, target in template.track_build_specs.targets.items():
        console.print(f"  {role}: {target.folder} ({target.format})")
    console.print(f"Estimated import count: {len(audio_files)}")


def _print_pt_error(exc: PtError) -> None:
    console.print(f"[red]{exc}[/red]")
    console.print(
        "[yellow]Check that Pro Tools is running, a session is open, and the Pro Tools "
        "Scripting SDK adapter is installed and enabled.[/yellow]"
    )


app.add_typer(session_app, name="session")
app.add_typer(audio_app, name="audio")
app.add_typer(clips_app, name="clips")
app.add_typer(tracks_app, name="tracks")
app.add_typer(routing_app, name="routing")
app.add_typer(preset_app, name="preset")
app.add_typer(stems_app, name="stems")
app.add_typer(export_app, name="export")


if __name__ == "__main__":
    app()
