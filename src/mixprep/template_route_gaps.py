"""Report template import plan items that need UI-assisted route resolution."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def unresolved_route_gaps(plan_data: Mapping[str, Any]) -> dict[str, Any]:
    """Return create-track plan items that cannot be safely applied through PTSL IDs."""
    imports = plan_data.get("imports")
    if not isinstance(imports, Sequence) or isinstance(imports, (str, bytes)):
        imports = []

    gaps: list[dict[str, Any]] = []
    for index, item in enumerate(imports):
        if not isinstance(item, Mapping) or item.get("action") != "create_audio_track":
            continue
        signalpath_id = _string(item.get("route_signalpath_id"))
        source = _string(item.get("route_signalpath_source"))
        warnings = item.get("warnings")
        warning_list = [str(value) for value in warnings] if isinstance(warnings, list) else []
        if signalpath_id and source not in {"unresolved_receiver_input", "receiver_main_output"}:
            continue
        gaps.append(
            {
                "plan_index": index,
                "source_path": _string(item.get("source_path")),
                "create_track_name": _string(item.get("create_track_name")),
                "route_reference_track_name": _string(item.get("route_reference_track_name")),
                "route_signalpath_source": source or None,
                "warnings": warning_list,
                "ui_resolution_hint": _ui_resolution_hint(item),
            }
        )

    return {
        "summary": {
            "unresolved_route_count": len(gaps),
            "requires_ui_resolution": bool(gaps),
        },
        "unresolved_routes": gaps,
    }


def _ui_resolution_hint(item: Mapping[str, Any]) -> str:
    receiver = _string(item.get("route_reference_track_name")) or "target receiver"
    track_name = _string(item.get("create_track_name")) or "new audio track"
    return f"Set {track_name} output to the bus/input feeding {receiver}."


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
