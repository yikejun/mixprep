#!/usr/bin/env python3
"""Debug PTSL GetTrackMainOutputAssignments behavior.

Run from the repo root while Pro Tools is open:

    .venv/bin/python scripts/ptsl_debug_main_outputs.py --tracks-json /tmp/ptsl_local.json
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import grpc


REPO_ROOT = Path(__file__).resolve().parents[1]
PTSL_GEN_DIR = REPO_ROOT / "src" / "mixprep" / "ptsl_gen"
if str(PTSL_GEN_DIR) not in sys.path:
    sys.path.insert(0, str(PTSL_GEN_DIR))

import PTSL_pb2 as ptsl_pb2  # noqa: E402
import PTSL_pb2_grpc as ptsl_pb2_grpc  # noqa: E402


def dumps(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def loads(raw: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) if not isinstance(value, str) else value


def command_name(command: int) -> str:
    return ptsl_pb2.CommandId.Name(command)


def status_name(status: int) -> str:
    return ptsl_pb2.TaskStatus.Name(status)


def make_request(
    command: int,
    body: dict[str, Any] | None,
    session_id: str,
    version: tuple[int, int, int],
    versioned_header: dict[str, Any] | None = None,
) -> ptsl_pb2.Request:
    header = ptsl_pb2.RequestHeader(
        task_id=str(uuid.uuid4()),
        command=command,
        version=version[0],
        version_minor=version[1],
        version_revision=version[2],
        session_id=session_id,
    )
    if versioned_header is not None:
        header.versioned_request_header_json = dumps(versioned_header)
    return ptsl_pb2.Request(header=header, request_body_json=dumps(body or {}))


def send_raw(
    stub: ptsl_pb2_grpc.PTSLStub,
    label: str,
    command: int,
    body: dict[str, Any] | None = None,
    session_id: str = "",
    version: tuple[int, int, int] = (2025, 12, 0),
    versioned_header: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> ptsl_pb2.Response | None:
    print(f"\n=== {label} ===")
    print(f"command: {command_name(command)}")
    print(f"version: {version[0]}.{version[1]}.{version[2]}")
    print(f"session_id: {session_id or '<empty>'}")
    print(f"versioned_header: {pretty(versioned_header) if versioned_header is not None else '<none>'}")
    print(f"body: {pretty(body or {})}")
    try:
        response = stub.SendGrpcRequest(
            make_request(command, body, session_id, version, versioned_header),
            timeout=timeout,
        )
    except Exception as exc:
        print(f"RPC exception: {type(exc).__name__}: {exc}")
        return None

    print(
        "response_header: "
        f"status={status_name(response.header.status)} "
        f"progress={response.header.progress} "
        f"version={response.header.version}.{response.header.version_minor}.{response.header.version_revision}"
    )
    print(f"response_body_json: {pretty(loads(response.response_body_json))}")
    print(f"response_error_json: {pretty(loads(response.response_error_json))}")
    return response


def field_type(field: Any) -> str:
    if field.message_type is not None:
        return "." + field.message_type.full_name
    if field.enum_type is not None:
        return "." + field.enum_type.full_name
    type_names = {
        value: key.removeprefix("TYPE_")
        for key, value in field.__class__.__dict__.items()
        if key.startswith("TYPE_")
    }
    return type_names.get(field.type, str(field.type))


def field_label(field: Any) -> str:
    if getattr(field, "is_repeated", False):
        return "repeated"
    if getattr(field, "is_required", False):
        return "required"
    return "optional"


def print_descriptor_notes() -> None:
    print("=== Proto descriptor notes ===")
    for name in (
        "GetTrackMainOutputAssignmentsRequestBody",
        "GetTrackMainOutputAssignmentsResponseBody",
        "SetTrackMainOutputAssignmentsRequestBody",
        "ClearTrackMainOutputAssignmentsRequestBody",
        "ExportSessionInfoAsTextRequestBody",
        "CreateSessionRequestBody",
        "RequestHeader",
        "VersionedRequestHeader",
    ):
        message = ptsl_pb2.DESCRIPTOR.message_types_by_name.get(name)
        print(f"\n{name}: {'FOUND' if message else 'MISSING'}")
        if message is None:
            continue
        for field in message.fields:
            print(
                f"  {field.number}: {field.name} "
                f"label={field_label(field)} json={field.json_name} type={field_type(field)}"
            )

    print("\ncloud fields:")
    found = False
    for message in ptsl_pb2.DESCRIPTOR.message_types_by_name.values():
        for field in message.fields:
            if "cloud" in field.name.lower() or "cloud" in field.json_name.lower():
                found = True
                print(f"  {message.name}.{field.name} json={field.json_name} type={field_type(field)}")
    if not found:
        print("  <none>")


def load_tracks(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text())
    tracks = data.get("tracks", {}).get("track_list", [])
    if not isinstance(tracks, list) or not tracks:
        raise RuntimeError(f"No tracks found in {path}")
    return tracks


def pick_tracks(tracks: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    first = tracks[0]
    audio = next((track for track in tracks if track.get("type") == "TType_Audio"), first)
    return first, audio


def export_session_info_bodies(output_path: str | None) -> list[tuple[str, dict[str, Any]]]:
    string_body = {
        "include_file_list": False,
        "include_clip_list": False,
        "include_markers": True,
        "include_plugin_list": False,
        "include_track_edls": False,
        "show_sub_frames": False,
        "include_user_timestamps": False,
        "track_list_type": "AllTracks",
        "fade_handling_type": "ShowCrossfades",
        "track_offset_options": "Samples",
        "text_as_file_format": "UTF8",
        "output_type": "String",
    }
    prefixed_string_body = string_body | {
        "track_list_type": "TListType_AllTracks",
        "fade_handling_type": "FHType_ShowCrossfades",
        "track_offset_options": "TOffsetOptions_Samples",
        "text_as_file_format": "TFFormat_UTF8",
        "output_type": "ESIOType_String",
    }
    bodies = [
        ("ExportSessionInfo string legacy enum names", string_body),
        ("ExportSessionInfo string prefixed enum names", prefixed_string_body),
    ]
    if output_path:
        file_body = string_body | {"output_type": "File", "output_path": output_path}
        bodies.append(("ExportSessionInfo file output", file_body))
    return bodies


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Debug PTSL main output assignment requests.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=31416)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--tracks-json", type=Path, default=Path("/tmp/ptsl_local.json"))
    parser.add_argument("--export-output-path", default="/tmp/ptsl_session_info.txt")
    args = parser.parse_args(argv)

    print_descriptor_notes()
    tracks = load_tracks(args.tracks_json)
    first, audio = pick_tracks(tracks)
    print("\n=== Track samples ===")
    print(f"first: {first.get('name')} {first.get('id')}")
    print(f"audio: {audio.get('name')} {audio.get('id')}")

    target = f"{args.host}:{args.port}"
    channel = grpc.insecure_channel(target)
    try:
        grpc.channel_ready_future(channel).result(timeout=args.timeout)
    except grpc.FutureTimeoutError:
        print(f"\nChannel not ready: {target}")
        return 2

    stub = ptsl_pb2_grpc.PTSLStub(channel)
    registration = send_raw(
        stub,
        "RegisterConnection",
        ptsl_pb2.CId_RegisterConnection,
        {"company_name": "MixPrep", "application_name": "MixPrep PTSL Debug"},
        timeout=args.timeout,
    )
    session_id = ""
    if registration is not None:
        body = loads(registration.response_body_json)
        if isinstance(body, dict):
            session_id = body.get("session_id", "")
    if not session_id:
        print("RegisterConnection did not return session_id.")
        return 3

    send_raw(stub, "GetSessionName", ptsl_pb2.CId_GetSessionName, session_id=session_id, timeout=args.timeout)
    send_raw(stub, "GetSessionPath", ptsl_pb2.CId_GetSessionPath, session_id=session_id, timeout=args.timeout)
    send_raw(stub, "GetSessionIDs", ptsl_pb2.CId_GetSessionIDs, session_id=session_id, timeout=args.timeout)
    version_response = send_raw(
        stub,
        "GetPTSLVersion",
        ptsl_pb2.CId_GetPTSLVersion,
        session_id=session_id,
        timeout=args.timeout,
    )
    live_version = (2025, 12, 0)
    if version_response is not None:
        body = loads(version_response.response_body_json)
        if isinstance(body, dict):
            live_version = (
                int(body.get("version", 2025)),
                int(body.get("version_minor", 12)),
                int(body.get("version_revision", 0)),
            )

    audio_id = audio["id"]
    first_id = first["id"]
    audio_name = audio["name"]
    cases = [
        ("GTM single track_ids list live version", {"track_ids": [audio_id]}, live_version, None),
        ("GTM two track_ids list live version", {"track_ids": [first_id, audio_id]}, live_version, None),
        ("GTM single track_ids list 2026.4.0 header", {"track_ids": [audio_id]}, (2026, 4, 0), None),
        ("GTM single track_ids as string", {"track_ids": audio_id}, live_version, None),
        ("GTM singular track_id", {"track_id": audio_id}, live_version, None),
        ("GTM track_names", {"track_names": [audio_name]}, live_version, None),
        ("GTM both id and name", {"track_ids": [audio_id], "track_names": [audio_name]}, live_version, None),
        ("GTM camelCase trackIds", {"trackIds": [audio_id]}, live_version, None),
        (
            "GTM versioned header snake_case batch",
            {"track_ids": [audio_id]},
            live_version,
            {"batch_job_header": {"id": str(uuid.uuid4()), "progress": 0}},
        ),
        (
            "GTM versioned header camelCase batch",
            {"track_ids": [audio_id]},
            live_version,
            {"batchJobHeader": {"id": str(uuid.uuid4()), "progress": 0}},
        ),
    ]
    for label, body, version, versioned_header in cases:
        send_raw(
            stub,
            label,
            ptsl_pb2.CId_GetTrackMainOutputAssignments,
            body,
            session_id=session_id,
            version=version,
            versioned_header=versioned_header,
            timeout=args.timeout,
        )

    for label, body in export_session_info_bodies(args.export_output_path):
        send_raw(
            stub,
            label,
            ptsl_pb2.CId_ExportSessionInfoAsText,
            body,
            session_id=session_id,
            version=live_version,
            timeout=max(args.timeout, 20.0),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
