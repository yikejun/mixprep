#!/usr/bin/env python3
"""Read Pro Tools session/template data through the PTSL gRPC API.

Run this after Pro Tools is open and its PTSL server is listening on
localhost:31416.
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


DEFAULT_TARGET = "localhost:31416"
CLIENT_VERSION = 2026
CLIENT_VERSION_MINOR = 4
CLIENT_VERSION_REVISION = 0


class PtslCommandError(RuntimeError):
    """Raised when a PTSL command returns a failed status."""


def _json_dumps(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _json_loads(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise PtslCommandError(f"Expected JSON object response, got {type(parsed).__name__}.")
    return parsed


def command_name(command: int) -> str:
    return ptsl_pb2.CommandId.Name(command)


def status_name(status: int) -> str:
    return ptsl_pb2.TaskStatus.Name(status)


def make_request(command: int, body: dict[str, Any] | None = None, session_id: str = "") -> ptsl_pb2.Request:
    return ptsl_pb2.Request(
        header=ptsl_pb2.RequestHeader(
            task_id=str(uuid.uuid4()),
            command=command,
            version=CLIENT_VERSION,
            version_minor=CLIENT_VERSION_MINOR,
            version_revision=CLIENT_VERSION_REVISION,
            session_id=session_id,
        ),
        request_body_json=_json_dumps(body or {}),
    )


def send_command(
    stub: ptsl_pb2_grpc.PTSLStub,
    command: int,
    body: dict[str, Any] | None = None,
    session_id: str = "",
    timeout: float = 10.0,
) -> dict[str, Any]:
    response = stub.SendGrpcRequest(make_request(command, body, session_id), timeout=timeout)
    status = response.header.status
    if status != ptsl_pb2.TStatus_Completed:
        error = _json_loads(response.response_error_json)
        raise PtslCommandError(
            f"{command_name(command)} returned {status_name(status)}: "
            f"{json.dumps(error, ensure_ascii=False) if error else response.response_error_json}"
        )
    return _json_loads(response.response_body_json)


def wait_for_channel(channel: grpc.Channel, target: str, timeout: float) -> None:
    try:
        grpc.channel_ready_future(channel).result(timeout=timeout)
    except grpc.FutureTimeoutError as exc:
        raise PtslCommandError(
            f"Could not connect to PTSL server at {target} within {timeout:g}s. "
            "Open Pro Tools and confirm PTSL is listening on port 31416."
        ) from exc


def read_template_data(args: argparse.Namespace) -> dict[str, Any]:
    target = f"{args.host}:{args.port}"
    channel = grpc.insecure_channel(target)
    wait_for_channel(channel, target, args.timeout)
    stub = ptsl_pb2_grpc.PTSLStub(channel)

    registration = send_command(
        stub,
        ptsl_pb2.CId_RegisterConnection,
        {"company_name": args.company_name, "application_name": args.application_name},
        timeout=args.timeout,
    )
    session_id = registration.get("session_id", "")
    if not session_id:
        raise PtslCommandError("RegisterConnection completed but did not return session_id.")

    host_ready = send_command(stub, ptsl_pb2.CId_HostReadyCheck, session_id=session_id, timeout=args.timeout)
    version = send_command(stub, ptsl_pb2.CId_GetPTSLVersion, session_id=session_id, timeout=args.timeout)
    tracks = send_command(
        stub,
        ptsl_pb2.CId_GetTrackList,
        {
            "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
            "is_filter_list_additive": True,
            "pagination_request": {"limit": args.limit, "offset": args.offset},
        },
        session_id=session_id,
        timeout=args.timeout,
    )

    return {
        "target": target,
        "session_id": session_id,
        "host_ready": host_ready,
        "ptsl_version": version,
        "track_count": len(tracks.get("track_list", [])),
        "tracks": tracks,
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read Pro Tools track list through PTSL gRPC.")
    parser.add_argument("--host", default="localhost", help="PTSL gRPC host.")
    parser.add_argument("--port", type=int, default=31416, help="PTSL gRPC port.")
    parser.add_argument("--timeout", type=float, default=10.0, help="Per-command timeout in seconds.")
    parser.add_argument("--company-name", default="MixPrep", help="Company name for RegisterConnection.")
    parser.add_argument("--application-name", default="MixPrep PTSL Reader", help="Application name for RegisterConnection.")
    parser.add_argument("--limit", type=int, default=0, help="Track pagination limit; 0 asks Pro Tools for all tracks.")
    parser.add_argument("--offset", type=int, default=0, help="Track pagination offset.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    try:
        data = read_template_data(args)
    except (grpc.RpcError, PtslCommandError, json.JSONDecodeError) as exc:
        print(f"PTSL read failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
