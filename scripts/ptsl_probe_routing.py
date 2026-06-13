#!/usr/bin/env python3
"""Probe PTSL routing/output related APIs and write a JSON debug report.

Run while Pro Tools is open and PTSL is listening:

    .venv/bin/python scripts/ptsl_probe_routing.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import grpc


REPO_ROOT = Path(__file__).resolve().parents[1]
PTSL_GEN_DIR = REPO_ROOT / "src" / "mixprep" / "ptsl_gen"
if str(PTSL_GEN_DIR) not in sys.path:
    sys.path.insert(0, str(PTSL_GEN_DIR))

import PTSL_pb2 as ptsl_pb2  # noqa: E402
import PTSL_pb2_grpc as ptsl_pb2_grpc  # noqa: E402


DEFAULT_OUT = Path("/tmp/routing_debug.json")
DEFAULT_EXPORT_TEXT = Path("/tmp/routing_debug_session_info.txt")
DEFAULT_CLIENT_VERSION = (2026, 4, 0)
LEGACY_CLIENT_VERSION = (2025, 12, 0)


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def json_loads(raw: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def enum_name(enum_type: str, value: int) -> str:
    try:
        return getattr(ptsl_pb2, enum_type).Name(value)
    except Exception:
        return str(value)


def command_name(command: int) -> str:
    return enum_name("CommandId", command)


def status_name(status: int) -> str:
    return enum_name("TaskStatus", status)


def now_ms() -> int:
    return int(time.time() * 1000)


def short_text(path: Path, limit: int = 200_000) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False}
    raw = path.read_text(errors="replace")
    return {
        "exists": True,
        "path": str(path),
        "size": path.stat().st_size,
        "line_count": raw.count("\n") + (1 if raw else 0),
        "head": raw[:limit],
        "truncated": len(raw) > limit,
    }


def descriptor_notes() -> dict[str, Any]:
    keywords = (
        "routing",
        "route",
        "output",
        "send",
        "signal",
        "monitor",
        "renderer",
        "assignment",
        "dynamic",
        "sessioninfo",
        "export",
        "mainout",
    )
    commands = []
    command_enum = ptsl_pb2.DESCRIPTOR.enum_types_by_name["CommandId"]
    for value in command_enum.values:
        lname = value.name.lower()
        if any(keyword in lname for keyword in keywords):
            commands.append({"number": value.number, "name": value.name})

    messages: dict[str, Any] = {}
    for name, desc in sorted(ptsl_pb2.DESCRIPTOR.message_types_by_name.items()):
        lname = name.lower()
        fields_text = " ".join(field.name.lower() for field in desc.fields)
        if any(keyword in lname or keyword in fields_text for keyword in keywords):
            messages[name] = [
                {
                    "number": field.number,
                    "name": field.name,
                    "json_name": field.json_name,
                    "label": "repeated" if field.is_repeated else "optional",
                    "type": (
                        field.message_type.full_name
                        if field.message_type is not None
                        else field.enum_type.full_name
                        if field.enum_type is not None
                        else field.type
                    ),
                }
                for field in desc.fields
            ]

    enums: dict[str, Any] = {}
    for name, desc in sorted(ptsl_pb2.DESCRIPTOR.enum_types_by_name.items()):
        enum_matches = any(keyword in name.lower() for keyword in keywords)
        value_matches = any(any(keyword in value.name.lower() for keyword in keywords) for value in desc.values)
        if enum_matches or value_matches:
            enums[name] = [{"number": value.number, "name": value.name} for value in desc.values]

    return {"commands": commands, "messages": messages, "enums": enums}


@dataclass(frozen=True)
class ProbeCase:
    label: str
    command: int
    body: dict[str, Any] | None = None
    version: tuple[int, int, int] | None = None
    versioned_header: dict[str, Any] | None = None
    timeout: float | None = None
    read_file_after: Path | None = None


class PTSLProbe:
    def __init__(self, stub: ptsl_pb2_grpc.PTSLStub, session_id: str, default_timeout: float) -> None:
        self.stub = stub
        self.session_id = session_id
        self.default_timeout = default_timeout

    def make_request(self, case: ProbeCase) -> ptsl_pb2.Request:
        version = case.version or DEFAULT_CLIENT_VERSION
        header = ptsl_pb2.RequestHeader(
            task_id=str(uuid.uuid4()),
            command=case.command,
            version=version[0],
            version_minor=version[1],
            version_revision=version[2],
            session_id=self.session_id,
        )
        if case.versioned_header is not None:
            header.versioned_request_header_json = json_dumps(case.versioned_header)
        return ptsl_pb2.Request(header=header, request_body_json=json_dumps(case.body or {}))

    def send(self, case: ProbeCase) -> dict[str, Any]:
        started = now_ms()
        record: dict[str, Any] = {
            "label": case.label,
            "command": command_name(case.command),
            "command_number": int(case.command),
            "version": ".".join(str(part) for part in (case.version or DEFAULT_CLIENT_VERSION)),
            "session_id_used": self.session_id,
            "versioned_header": case.versioned_header,
            "request_body": case.body or {},
        }
        try:
            response = self.stub.SendGrpcRequest(
                self.make_request(case),
                timeout=case.timeout or self.default_timeout,
            )
            record.update(
                {
                    "ok": response.header.status == ptsl_pb2.TStatus_Completed,
                    "elapsed_ms": now_ms() - started,
                    "response_header": {
                        "task_id": response.header.task_id,
                        "command": command_name(response.header.command),
                        "status": status_name(response.header.status),
                        "status_number": int(response.header.status),
                        "progress": response.header.progress,
                        "version": response.header.version,
                        "version_minor": response.header.version_minor,
                        "version_revision": response.header.version_revision,
                        "versioned_response_header_json": json_loads(
                            response.header.versioned_response_header_json
                        ),
                    },
                    "response_body": json_loads(response.response_body_json),
                    "response_error": json_loads(response.response_error_json),
                }
            )
        except Exception as exc:
            record.update(
                {
                    "ok": False,
                    "elapsed_ms": now_ms() - started,
                    "exception_type": type(exc).__name__,
                    "exception": str(exc),
                    "traceback": traceback.format_exc(),
                }
            )
        if case.read_file_after is not None:
            record["file_after"] = short_text(case.read_file_after)
        return record


def register(stub: ptsl_pb2_grpc.PTSLStub, timeout: float) -> tuple[str, dict[str, Any]]:
    probe = PTSLProbe(stub, "", timeout)
    result = probe.send(
        ProbeCase(
            "RegisterConnection",
            ptsl_pb2.CId_RegisterConnection,
            {"company_name": "MixPrep", "application_name": "MixPrep Routing Probe"},
            timeout=timeout,
        )
    )
    body = result.get("response_body")
    session_id = body.get("session_id", "") if isinstance(body, dict) else ""
    return session_id, result


def track_ids_from_track_list(track_list_body: Any) -> dict[str, Any]:
    tracks = track_list_body.get("track_list", []) if isinstance(track_list_body, dict) else []
    if not isinstance(tracks, list):
        tracks = []
    valid = [track for track in tracks if isinstance(track, dict)]
    audio_like = [
        track
        for track in valid
        if track.get("type") in {"TType_Audio", "AudioTrack", "TType_Aux", "TType_RoutingFolder", "TType_Instrument"}
    ]
    first_batch = valid[: min(len(valid), 32)]
    return {
        "tracks": valid,
        "first": valid[0] if valid else None,
        "audio_like_first": audio_like[0] if audio_like else (valid[0] if valid else None),
        "all_ids": [track.get("id") for track in valid if track.get("id")],
        "all_compressed_ids": [track.get("id_compressed") for track in valid if track.get("id_compressed")],
        "first_batch_ids": [track.get("id") for track in first_batch if track.get("id")],
        "first_batch_compressed_ids": [track.get("id_compressed") for track in first_batch if track.get("id_compressed")],
        "names": [track.get("name") for track in valid if track.get("name")],
    }


def export_session_info_cases(export_path: Path) -> list[ProbeCase]:
    base_snake = {
        "include_file_list": True,
        "include_clip_list": False,
        "include_markers": True,
        "include_plugin_list": True,
        "include_track_edls": True,
        "show_sub_frames": False,
        "include_user_timestamps": True,
        "track_list_type": "TListType_AllTracks",
        "fade_handling_type": "FHType_ShowCrossfades",
        "track_offset_options": "TOOptions_Samples",
        "text_as_file_format": "TFFormat_UTF8",
        "location_type": "TLType_Samples",
    }
    base_camel = {
        "includeFileList": True,
        "includeClipList": False,
        "includeMarkers": True,
        "includePluginList": True,
        "includeTrackEdls": True,
        "showSubFrames": False,
        "includeUserTimestamps": True,
        "trackListType": "TListType_AllTracks",
        "fadeHandlingType": "FHType_ShowCrossfades",
        "trackOffsetOptions": "TOOptions_Samples",
        "textAsFileFormat": "TFFormat_UTF8",
        "locationType": "TLType_Samples",
    }
    return [
        ProbeCase(
            "ExportSessionInfo string snake_case canonical enums",
            ptsl_pb2.CId_ExportSessionInfoAsText,
            base_snake | {"output_type": "ESIOType_String"},
            timeout=45,
        ),
        ProbeCase(
            "ExportSessionInfo string snake_case alternate enum",
            ptsl_pb2.CId_ExportSessionInfoAsText,
            base_snake | {"output_type": "ESI_String"},
            timeout=45,
        ),
        ProbeCase(
            "ExportSessionInfo string snake_case numeric enums",
            ptsl_pb2.CId_ExportSessionInfoAsText,
            {
                "include_file_list": True,
                "include_clip_list": False,
                "include_markers": True,
                "include_plugin_list": True,
                "include_track_edls": True,
                "show_sub_frames": False,
                "include_user_timestamps": True,
                "track_list_type": 1,
                "fade_handling_type": 1,
                "track_offset_options": 5,
                "text_as_file_format": 2,
                "output_type": 2,
                "location_type": 1,
            },
            timeout=45,
        ),
        ProbeCase(
            "ExportSessionInfo string camelCase canonical enums",
            ptsl_pb2.CId_ExportSessionInfoAsText,
            base_camel | {"outputType": "ESIOType_String"},
            timeout=45,
        ),
        ProbeCase(
            "ExportSessionInfo file snake_case canonical enums",
            ptsl_pb2.CId_ExportSessionInfoAsText,
            base_snake | {"output_type": "ESIOType_File", "output_path": str(export_path)},
            timeout=45,
            read_file_after=export_path,
        ),
        ProbeCase(
            "ExportSessionInfo minimal string",
            ptsl_pb2.CId_ExportSessionInfoAsText,
            {"output_type": "ESIOType_String"},
            timeout=45,
        ),
    ]


def build_main_output_cases(track_info: dict[str, Any], live_version: tuple[int, int, int]) -> list[ProbeCase]:
    first = track_info["first"] or {}
    audio_first = track_info["audio_like_first"] or {}
    first_id = first.get("id")
    audio_id = audio_first.get("id")
    audio_compressed = audio_first.get("id_compressed")
    batch_ids = track_info["first_batch_ids"]
    all_ids = track_info["all_ids"]
    batch_compressed = track_info["first_batch_compressed_ids"]

    candidate_cases: list[tuple[str, dict[str, Any]]] = []
    if audio_id:
        candidate_cases.extend(
            [
                ("GetTrackMainOutputAssignments one audio-like id", {"track_ids": [audio_id]}),
                ("GetTrackMainOutputAssignments one audio-like id as scalar", {"track_ids": audio_id}),
                ("GetTrackMainOutputAssignments singular track_id", {"track_id": audio_id}),
                ("GetTrackMainOutputAssignments camelCase trackIds", {"trackIds": [audio_id]}),
            ]
        )
    if audio_compressed:
        candidate_cases.append(
            ("GetTrackMainOutputAssignments one audio-like id_compressed", {"track_ids": [audio_compressed]})
        )
    if first_id and first_id != audio_id:
        candidate_cases.append(("GetTrackMainOutputAssignments first track id", {"track_ids": [first_id]}))
    if batch_ids:
        candidate_cases.append(("GetTrackMainOutputAssignments first 32 ids", {"track_ids": batch_ids}))
    if batch_compressed:
        candidate_cases.append(
            ("GetTrackMainOutputAssignments first 32 id_compressed values", {"track_ids": batch_compressed})
        )
    if all_ids:
        candidate_cases.append(("GetTrackMainOutputAssignments all ids one request", {"track_ids": all_ids}))

    versions = [
        ("live", live_version),
        ("2026.4.0", DEFAULT_CLIENT_VERSION),
        ("2025.12.0", LEGACY_CLIENT_VERSION),
    ]
    cases: list[ProbeCase] = []
    seen: set[tuple[str, str, tuple[int, int, int]]] = set()
    for label, body in candidate_cases:
        for version_label, version in versions:
            key = (label, json_dumps(body), version)
            if key in seen:
                continue
            seen.add(key)
            cases.append(
                ProbeCase(
                    f"{label} version {version_label}",
                    ptsl_pb2.CId_GetTrackMainOutputAssignments,
                    body,
                    version=version,
                    timeout=20,
                )
            )
    if audio_id:
        cases.extend(
            [
                ProbeCase(
                    "GetTrackMainOutputAssignments versioned batch header snake_case",
                    ptsl_pb2.CId_GetTrackMainOutputAssignments,
                    {"track_ids": [audio_id]},
                    version=live_version,
                    versioned_header={"batch_job_header": {"id": str(uuid.uuid4()), "progress": 0}},
                    timeout=20,
                ),
                ProbeCase(
                    "GetTrackMainOutputAssignments versioned batch header camelCase",
                    ptsl_pb2.CId_GetTrackMainOutputAssignments,
                    {"track_ids": [audio_id]},
                    version=live_version,
                    versioned_header={"batchJobHeader": {"id": str(uuid.uuid4()), "progress": 0}},
                    timeout=20,
                ),
            ]
        )
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe PTSL routing/output APIs.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=31416)
    parser.add_argument("--timeout", type=float, default=12.0)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--export-text", type=Path, default=DEFAULT_EXPORT_TEXT)
    args = parser.parse_args(argv)

    target = f"{args.host}:{args.port}"
    report: dict[str, Any] = {
        "target": target,
        "generated_at_epoch_ms": now_ms(),
        "repo_root": str(REPO_ROOT),
        "descriptor_notes": descriptor_notes(),
        "skipped_destructive_or_mutating_commands": [
            "CId_CreateSignalPath",
            "CId_SetTrackMainOutputAssignments",
            "CId_ClearTrackMainOutputAssignments",
            "CId_DeleteSignalPaths",
            "CId_ShowRendererWindow",
        ],
        "probes": [],
    }

    channel = grpc.insecure_channel(target)
    try:
        grpc.channel_ready_future(channel).result(timeout=args.timeout)
    except grpc.FutureTimeoutError:
        report["fatal"] = f"Channel not ready: {target}"
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"Wrote {args.out}")
        return 2

    stub = ptsl_pb2_grpc.PTSLStub(channel)
    session_id, registration = register(stub, args.timeout)
    report["probes"].append(registration)
    report["session_id"] = session_id
    if not session_id:
        report["fatal"] = "RegisterConnection did not return session_id."
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"Wrote {args.out}")
        return 3

    probe = PTSLProbe(stub, session_id, args.timeout)

    base_cases = [
        ProbeCase("HostReadyCheck", ptsl_pb2.CId_HostReadyCheck),
        ProbeCase("GetPTSLVersion", ptsl_pb2.CId_GetPTSLVersion),
        ProbeCase("GetSessionName", ptsl_pb2.CId_GetSessionName),
        ProbeCase("GetSessionPath", ptsl_pb2.CId_GetSessionPath),
        ProbeCase("GetSessionIDs", ptsl_pb2.CId_GetSessionIDs),
        ProbeCase("GetSessionAudioFormat", ptsl_pb2.CId_GetSessionAudioFormat),
        ProbeCase("GetSessionSampleRate", ptsl_pb2.CId_GetSessionSampleRate),
        ProbeCase("GetSessionBitDepth", ptsl_pb2.CId_GetSessionBitDepth),
        ProbeCase(
            "GetTrackList all snake_case",
            ptsl_pb2.CId_GetTrackList,
            {
                "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
                "is_filter_list_additive": True,
                "pagination_request": {"limit": 0, "offset": 0},
            },
        ),
        ProbeCase(
            "GetTrackList all camelCase",
            ptsl_pb2.CId_GetTrackList,
            {
                "trackFilterList": [{"filter": "TLFilter_All", "isInverted": False}],
                "isFilterListAdditive": True,
                "paginationRequest": {"limit": 0, "offset": 0},
            },
        ),
        ProbeCase("GetMonitorOutputPath empty", ptsl_pb2.CId_GetMonitorOutputPath),
        ProbeCase("GetRendererOutSignalPath empty", ptsl_pb2.CId_GetRendererOutSignalPath),
    ]

    for case in base_cases:
        report["probes"].append(probe.send(case))

    version_body = next(
        (
            item.get("response_body")
            for item in report["probes"]
            if item.get("label") == "GetPTSLVersion" and isinstance(item.get("response_body"), dict)
        ),
        {},
    )
    live_version = (
        int(version_body.get("version", DEFAULT_CLIENT_VERSION[0])),
        int(version_body.get("version_minor", DEFAULT_CLIENT_VERSION[1])),
        int(version_body.get("version_revision", DEFAULT_CLIENT_VERSION[2])),
    )
    report["live_version_inferred"] = ".".join(str(part) for part in live_version)

    source_types: list[Any] = [
        "EMSType_PhysicalOut",
        "PhysicalOut",
        1,
        "EMSType_Bus",
        "Bus",
        2,
        "EMSType_Output",
        "Output",
        3,
        "EMSType_Renderer",
        "Renderer",
        4,
        "EMSType_Unknown",
        0,
    ]
    for source_type in source_types:
        report["probes"].append(
            probe.send(
                ProbeCase(
                    f"GetExportMixSourceList type={source_type!r}",
                    ptsl_pb2.CId_GetExportMixSourceList,
                    {"type": source_type},
                    timeout=20,
                )
            )
        )

    dynamic_property_types: list[Any] = [
        "DP_EM_CodecInfo",
        "DPType_CodecInfo",
        1,
        "DP_EM_DolbyAtmosInfo",
        "DPType_DolbyAtmosInfo",
        2,
        "DPType_Unknown",
        0,
    ]
    for property_type in dynamic_property_types:
        report["probes"].append(
            probe.send(
                ProbeCase(
                    f"GetDynamicProperties property_type={property_type!r}",
                    ptsl_pb2.CId_GetDynamicProperties,
                    {"property_type": property_type},
                    timeout=20,
                )
            )
        )

    track_list_body = next(
        (
            item.get("response_body")
            for item in report["probes"]
            if item.get("label") == "GetTrackList all snake_case" and isinstance(item.get("response_body"), dict)
        ),
        {},
    )
    track_info = track_ids_from_track_list(track_list_body)
    report["track_summary"] = {
        "track_count": len(track_info["tracks"]),
        "first": track_info["first"],
        "audio_like_first": track_info["audio_like_first"],
        "first_10_ids": track_info["all_ids"][:10],
        "first_10_id_compressed": track_info["all_compressed_ids"][:10],
        "first_20_names": track_info["names"][:20],
    }

    for case in build_main_output_cases(track_info, live_version):
        report["probes"].append(probe.send(case))

    if args.export_text.exists():
        args.export_text.unlink()
    for case in export_session_info_cases(args.export_text):
        report["probes"].append(probe.send(case))

    routing_keywords = ("output", "bus", "send", "routing", "path", "assign", "main", "renderer", "monitor")
    report["possible_routing_payloads"] = [
        {
            "label": item.get("label"),
            "command": item.get("command"),
            "ok": item.get("ok"),
            "response_body": item.get("response_body"),
            "response_error": item.get("response_error"),
            "file_after": item.get("file_after"),
        }
        for item in report["probes"]
        if any(keyword in json.dumps(item, ensure_ascii=False).lower() for keyword in routing_keywords)
    ]

    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
