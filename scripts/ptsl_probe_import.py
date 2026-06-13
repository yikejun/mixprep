#!/usr/bin/env python3
"""Systematically probe PTSL CId_Import payload shapes.

Run only while Pro Tools is open with a blank target session already active:

    .venv/bin/python scripts/ptsl_probe_import.py

This script intentionally uses CId_Import with import_type=Session. It does not
open or create a session. Successful cases may import the template as new
tracks; run against a disposable blank session.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import grpc


REPO_ROOT = Path(__file__).resolve().parents[1]
PTSL_GEN_DIR = REPO_ROOT / "src" / "mixprep" / "ptsl_gen"
if str(PTSL_GEN_DIR) not in sys.path:
    sys.path.insert(0, str(PTSL_GEN_DIR))

import PTSL_pb2 as ptsl_pb2  # noqa: E402
import PTSL_pb2_grpc as ptsl_pb2_grpc  # noqa: E402


DEFAULT_CLIENT_VERSION = (2026, 4, 0)
DEFAULT_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "pop.ptx"
DEFAULT_RESULTS_PATH = Path("/tmp/ptsl_import_probe.json")


@dataclass(frozen=True)
class ProbeCase:
    label: str
    body: dict[str, Any]


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def json_loads(raw: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def command_name(command: int) -> str:
    return ptsl_pb2.CommandId.Name(command)


def status_name(status: int) -> str:
    return ptsl_pb2.TaskStatus.Name(status)


def make_request(
    command: int,
    body: dict[str, Any] | None,
    session_id: str,
    version: tuple[int, int, int],
) -> ptsl_pb2.Request:
    return ptsl_pb2.Request(
        header=ptsl_pb2.RequestHeader(
            task_id=str(uuid.uuid4()),
            command=command,
            version=version[0],
            version_minor=version[1],
            version_revision=version[2],
            session_id=session_id,
        ),
        request_body_json=json_dumps(body or {}),
    )


def extract_error_messages(error: Any) -> list[str]:
    if error is None:
        return []
    if isinstance(error, str):
        return [error]
    if isinstance(error, dict):
        messages: list[str] = []
        errors = error.get("errors")
        if isinstance(errors, list):
            for item in errors:
                if isinstance(item, dict):
                    message = item.get("command_error_message")
                    if isinstance(message, str) and message:
                        messages.append(message)
                elif isinstance(item, str):
                    messages.append(item)
        for key in ("command_error_message", "message", "error"):
            value = error.get(key)
            if isinstance(value, str) and value:
                messages.append(value)
        return messages
    return [str(error)]


def response_record(response: ptsl_pb2.Response) -> dict[str, Any]:
    error = json_loads(response.response_error_json)
    return {
        "header": {
            "task_id": response.header.task_id,
            "command": command_name(response.header.command),
            "command_number": int(response.header.command),
            "status": status_name(response.header.status),
            "status_number": int(response.header.status),
            "progress": response.header.progress,
            "version": response.header.version,
            "version_minor": response.header.version_minor,
            "version_revision": response.header.version_revision,
            "versioned_response_header_json": json_loads(response.header.versioned_response_header_json),
        },
        "body": json_loads(response.response_body_json),
        "error": error,
        "error_messages": extract_error_messages(error),
        "raw_body_json": response.response_body_json,
        "raw_error_json": response.response_error_json,
    }


def send(
    stub: ptsl_pb2_grpc.PTSLStub,
    command: int,
    body: dict[str, Any] | None,
    session_id: str,
    version: tuple[int, int, int],
    timeout: float,
) -> dict[str, Any]:
    request = make_request(command, body, session_id, version)
    try:
        response = stub.SendGrpcRequest(request, timeout=timeout)
        record = response_record(response)
        ok = response.header.status == ptsl_pb2.TStatus_Completed
        return {
            "ok": ok,
            "status": "PASS" if ok else "FAIL",
            "request": {
                "task_id": request.header.task_id,
                "command": command_name(command),
                "command_number": int(command),
                "session_id": session_id,
                "body": body or {},
                "body_json": request.request_body_json,
            },
            "response": record,
            "error_message": "; ".join(record["error_messages"]),
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": "FAIL",
            "request": {
                "task_id": request.header.task_id,
                "command": command_name(command),
                "command_number": int(command),
                "session_id": session_id,
                "body": body or {},
                "body_json": request.request_body_json,
            },
            "exception_type": type(exc).__name__,
            "exception": str(exc),
            "traceback": traceback.format_exc(),
            "error_message": str(exc),
        }


def enum_values(mode: str) -> dict[str, Any]:
    """Return enum values for a probe mode.

    The "short_names" values intentionally follow the names from the probe
    request, even where generated descriptors also expose prefixed aliases.
    """
    if mode == "numbers":
        return {
            "import_type": 1,
            "audio_options": 2,
            "match_options": 3,
            "playlist_options": 1,
            "timecode_mapping_units": 1,
            "audio_operations": 3,
            "spot_location_type": 1,
            "timeline_time_type": 8,
        }
    if mode == "short_names":
        return {
            "import_type": "Session",
            "audio_options": "CopyFromSourceAudio",
            "match_options": "ImportAsNewTrack",
            "playlist_options": "ImportReplaceExistingPlaylists",
            "timecode_mapping_units": "MaintainAbsoluteTimeCodeValues",
            "audio_operations": "AOperations_CopyAudio",
            "spot_location_type": "Start",
            "timeline_time_type": "TLType_Seconds",
        }
    raise ValueError(f"Unsupported enum mode: {mode}")


def base_session_data(enum_mode: str, handle_size: int | None) -> dict[str, Any]:
    values = enum_values(enum_mode)
    session_data: dict[str, Any] = {
        "audio_options": values["audio_options"],
        "match_options": values["match_options"],
        "playlist_options": values["playlist_options"],
        "timecode_mapping_units": values["timecode_mapping_units"],
        "timecode_mapping_start_time": "0",
        "adjust_session_start_time_to_match_source": False,
    }
    if handle_size is not None:
        session_data["audio_handle_size"] = handle_size
    return session_data


def track_data_variants() -> list[tuple[str, dict[str, Any] | None]]:
    return [
        ("trackdata_omit", None),
        (
            "trackdata_clips_media_only",
            {
                "clip_gain": False,
                "clips_and_media": True,
                "volume_automation": False,
            },
        ),
        (
            "trackdata_all_false",
            {
                "clip_gain": False,
                "clips_and_media": False,
                "volume_automation": False,
            },
        ),
        (
            "trackdata_all_true",
            {
                "clip_gain": True,
                "clips_and_media": True,
                "volume_automation": True,
            },
        ),
    ]


def audio_data_variant(name: str, enum_mode: str) -> dict[str, Any] | None:
    values = enum_values(enum_mode)
    if name == "audio_omit":
        return None
    if name == "audio_empty":
        return {}
    if name == "audio_new_timeline_location":
        return {
            "audio_operations": values["audio_operations"],
            "location_data": {
                "location": {
                    "location": "0",
                    "time_type": values["timeline_time_type"],
                },
            },
        }
    if name == "audio_old_spot_location":
        return {
            "audio_operations": values["audio_operations"],
            "location_data": {
                "location_type": values["spot_location_type"],
                "location_value": "0",
            },
        }
    raise ValueError(f"Unsupported audio_data variant: {name}")


def build_cases(template_path: Path) -> list[ProbeCase]:
    cases: list[ProbeCase] = []
    enum_modes = ("numbers", "short_names")
    handle_variants: list[tuple[str, int | None]] = [
        ("handle_500", 500),
        ("handle_zero", 0),
        ("handle_omit", None),
    ]
    audio_variants = (
        "audio_omit",
        "audio_empty",
        "audio_new_timeline_location",
        "audio_old_spot_location",
    )

    for enum_mode in enum_modes:
        values = enum_values(enum_mode)
        for handle_label, handle_size in handle_variants:
            for track_label, track_data in track_data_variants():
                session_data = base_session_data(enum_mode, handle_size)
                if track_data is not None:
                    session_data["track_data_to_import"] = copy.deepcopy(track_data)
                for audio_label in audio_variants:
                    body: dict[str, Any] = {
                        "session_path": str(template_path),
                        "import_type": values["import_type"],
                        "session_data": copy.deepcopy(session_data),
                    }
                    audio_data = audio_data_variant(audio_label, enum_mode)
                    if audio_data is not None:
                        body["audio_data"] = audio_data
                    cases.append(
                        ProbeCase(
                            label="__".join((enum_mode, handle_label, track_label, audio_label)),
                            body=body,
                        )
                    )
    return cases


def register(
    stub: ptsl_pb2_grpc.PTSLStub,
    args: argparse.Namespace,
    version: tuple[int, int, int],
) -> tuple[str, dict[str, Any]]:
    registration = send(
        stub,
        ptsl_pb2.CId_RegisterConnection,
        {"company_name": args.company_name, "application_name": args.application_name},
        "",
        version,
        args.timeout,
    )
    session_id = ""
    resp = registration.get("response")
    if isinstance(resp, dict):
        body_data = resp.get("body")
        if isinstance(body_data, dict):
            session_id = body_data.get("session_id", "")
    if not session_id:
        import sys as _sys
        print("DEBUG registration:", json.dumps({k: str(v)[:200] for k, v in registration.items()}, ensure_ascii=False), file=_sys.stderr)
    return session_id, registration


def run_probe(args: argparse.Namespace) -> dict[str, Any]:
    target = f"{args.host}:{args.port}"
    channel = grpc.insecure_channel(target)
    grpc.channel_ready_future(channel).result(timeout=args.timeout)
    stub = ptsl_pb2_grpc.PTSLStub(channel)
    version = tuple(args.version)

    session_id, registration = register(stub, args, version)
    if not session_id:
        raise RuntimeError("RegisterConnection did not return session_id.")

    results: dict[str, Any] = {
        "generated_at_utc": utc_iso(),
        "target": target,
        "template_path": str(args.template_path),
        "results_path": str(args.results_path),
        "client_version": {
            "version": version[0],
            "version_minor": version[1],
            "version_revision": version[2],
        },
        "notes": [
            "Each probe uses CId_Import with import_type=Session.",
            "The target Pro Tools session must already be open.",
            "Successful cases may import tracks; use a disposable blank session.",
            "match_options is ImportAsNewTrack in every case to avoid altering existing tracks.",
        ],
        "registration": registration,
        "preflight": [],
        "cases": [],
        "summary": {},
    }

    for label, command in (
        ("host_ready_check", ptsl_pb2.CId_HostReadyCheck),
        ("get_ptsl_version", ptsl_pb2.CId_GetPTSLVersion),
    ):
        preflight = send(stub, command, {}, session_id, version, args.timeout)
        preflight["label"] = label
        results["preflight"].append(preflight)

    cases = build_cases(args.template_path)
    for index, case in enumerate(cases, start=1):
        result = send(stub, ptsl_pb2.CId_Import, case.body, session_id, version, args.timeout)
        result["index"] = index
        result["label"] = case.label
        print(f"{index:03d}/{len(cases):03d} {result['status']} {case.label}: {result.get('error_message', '')}")
        results["cases"].append(result)
        args.results_path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
        if result["ok"] and args.stop_after_first_pass:
            break

    pass_count = sum(1 for item in results["cases"] if item.get("ok"))
    fail_count = len(results["cases"]) - pass_count
    results["summary"] = {
        "case_count": len(results["cases"]),
        "pass_count": pass_count,
        "fail_count": fail_count,
        "stopped_after_first_pass": bool(args.stop_after_first_pass and pass_count),
    }
    args.results_path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    return results


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe PTSL CId_Import parameter combinations.")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=31416)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--company-name", default="MixPrep")
    parser.add_argument("--application-name", default="MixPrep CId_Import Probe")
    parser.add_argument("--template-path", type=Path, default=DEFAULT_TEMPLATE_PATH)
    parser.add_argument("--results-path", type=Path, default=DEFAULT_RESULTS_PATH)
    parser.add_argument("--version", nargs=3, type=int, default=DEFAULT_CLIENT_VERSION, metavar=("MAJOR", "MINOR", "REV"))
    parser.add_argument(
        "--stop-after-first-pass",
        action="store_true",
        help="Stop after the first completed import to limit changes to the open session.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    args.results_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        results = run_probe(args)
    except Exception as exc:
        failure = {
            "generated_at_utc": utc_iso(),
            "target": f"{args.host}:{args.port}",
            "template_path": str(args.template_path),
            "ok": False,
            "failure_phase": "connect_or_register_or_probe",
            "exception_type": type(exc).__name__,
            "exception": str(exc),
            "traceback": traceback.format_exc(),
        }
        args.results_path.write_text(json.dumps(failure, ensure_ascii=False, indent=2))
        print(f"PTSL import probe failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        print(f"Failure record: {args.results_path}", file=sys.stderr)
        return 1

    print(json.dumps({"results_path": results["results_path"], "summary": results["summary"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
