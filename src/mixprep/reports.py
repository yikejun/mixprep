"""Session report generation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from mixprep.export_stems import StemExportPlan, define_stem_groups, read_session_tracks, validate_session_routing
from mixprep.presets import MixPrepPreset
from mixprep.pt_sdk import PtClient, PtError


@dataclass(frozen=True)
class SessionReport:
    """Markdown and JSON-ready report for a MixPrep session."""

    data: Mapping[str, Any]
    markdown: str


def generate_session_report(
    client: PtClient,
    preset: MixPrepPreset,
    *,
    stem_plan: StemExportPlan | None = None,
) -> SessionReport:
    """Read the active session and generate report content."""
    tracks = read_session_tracks(client)
    clips = _read_clip_list(client)
    routing = validate_session_routing(client, preset)
    stems = stem_plan.report_dict()["stem_groups"] if stem_plan is not None else [
        {
            "key": group.key,
            "name": group.name,
            "destination_track": group.destination_track,
            "expected_format": group.expected_format,
            "tracks": list(group.tracks),
        }
        for group in define_stem_groups(preset)
    ]
    data = {
        "preset": preset.key,
        "tracks": [dict(track) for track in tracks],
        "routing": routing,
        "clips": [dict(clip) for clip in clips],
        "stems": stems,
    }
    return SessionReport(data=data, markdown=render_markdown_report(data))


def write_session_report(report: SessionReport, output_dir: str | Path, *, basename: str = "mixprep_report") -> tuple[Path, Path]:
    """Write Markdown and JSON report files."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    markdown_path = directory / f"{basename}.md"
    json_path = directory / f"{basename}.json"
    markdown_path.write_text(report.markdown, encoding="utf-8")
    json_path.write_text(json.dumps(report.data, indent=2, ensure_ascii=False), encoding="utf-8")
    return markdown_path, json_path


def render_markdown_report(data: Mapping[str, Any]) -> str:
    """Render a compact Markdown session report."""
    tracks = data.get("tracks", [])
    clips = data.get("clips", [])
    routing = data.get("routing", {})
    stems = data.get("stems", [])
    lines = [
        "# MixPrep Session Report",
        "",
        f"- Preset: {data.get('preset')}",
        f"- Tracks: {len(tracks) if isinstance(tracks, list) else 0}",
        f"- Clips: {len(clips) if isinstance(clips, list) else 0}",
        f"- Routing OK: {bool(routing.get('ok')) if isinstance(routing, Mapping) else False}",
        "",
        "## Tracks",
    ]
    if isinstance(tracks, list):
        for track in tracks:
            if isinstance(track, Mapping):
                lines.append(f"- {track.get('name', '')} ({track.get('format', 'unknown')})")
    lines.extend(["", "## Stem Groups"])
    if isinstance(stems, list):
        for stem in stems:
            if isinstance(stem, Mapping):
                lines.append(f"- {stem.get('name')}: {len(stem.get('tracks', []))} tracks")
    lines.extend(["", "## Routing Issues"])
    issues = routing.get("issues", []) if isinstance(routing, Mapping) else []
    if isinstance(issues, list) and issues:
        for issue in issues:
            if isinstance(issue, Mapping):
                lines.append(f"- {issue.get('track')}: expected {issue.get('expected')}, actual {issue.get('actual')}")
    else:
        lines.append("- None")
    return "\n".join(lines) + "\n"


def _read_clip_list(client: PtClient) -> list[Mapping[str, Any]]:
    try:
        response = client.call("CId_GetClipList", {})
    except PtError:
        return []
    clips = response.get("clip_list", []) if isinstance(response, Mapping) else []
    return [clip for clip in clips if isinstance(clip, Mapping)]
