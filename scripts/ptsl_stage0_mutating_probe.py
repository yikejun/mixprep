#!/usr/bin/env python3
"""Probe Stage 0 mutating PTSL commands.

Run while Pro Tools is open with the intended template session active:

    .venv/bin/python scripts/ptsl_stage0_mutating_probe.py
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import traceback
import uuid
import wave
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
DEFAULT_OUT_DIR = Path("/tmp")
DEFAULT_REFERENCE_PATH = REPO_ROOT / "presets" / "ptsl_payload_refs" / "stage0_mutating_payloads.json"


@dataclass(frozen=True)
class ProbeCase:
    label: str
    command: int
    body: dict[str, Any] | None = None
    session_id: str = ""


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def json_loads(raw: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def command_name(command: int) -> str:
    return ptsl_pb2.CommandId.Name(command)


def status_name(status: int) -> str:
    return ptsl_pb2.TaskStatus.Name(status)


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def safe_label(label: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in label).strip("_")


def make_request(case: ProbeCase, version: tuple[int, int, int]) -> ptsl_pb2.Request:
    return ptsl_pb2.Request(
        header=ptsl_pb2.RequestHeader(
            task_id=str(uuid.uuid4()),
            command=case.command,
            version=version[0],
            version_minor=version[1],
            version_revision=version[2],
            session_id=case.session_id,
        ),
        request_body_json=json_dumps(case.body or {}),
    )


def response_record(response: ptsl_pb2.Response) -> dict[str, Any]:
    return {
        "header": {
            "task_id": response.header.task_id,
            "command": command_name(response.header.command),
            "status": status_name(response.header.status),
            "status_number": int(response.header.status),
            "progress": response.header.progress,
            "version": response.header.version,
            "version_minor": response.header.version_minor,
            "version_revision": response.header.version_revision,
            "versioned_response_header_json": json_loads(response.header.versioned_response_header_json),
        },
        "body": json_loads(response.response_body_json),
        "error": json_loads(response.response_error_json),
    }


class Stage0Probe:
    def __init__(
        self,
        stub: ptsl_pb2_grpc.PTSLStub,
        version: tuple[int, int, int],
        timeout: float,
        out_dir: Path,
        run_id: str,
    ) -> None:
        self.stub = stub
        self.version = version
        self.timeout = timeout
        self.out_dir = out_dir
        self.run_id = run_id

    def send(self, case: ProbeCase) -> dict[str, Any]:
        request = make_request(case, self.version)
        request_record = {
            "label": case.label,
            "command": command_name(case.command),
            "command_number": int(case.command),
            "session_id_used": case.session_id,
            "version": {
                "version": self.version[0],
                "version_minor": self.version[1],
                "version_revision": self.version[2],
            },
            "request_body": case.body or {},
            "request_body_json": request.request_body_json,
        }

        prefix = self.out_dir / f"mixprep_stage0_ptsl_{self.run_id}_{safe_label(case.label)}"
        prefix.with_suffix(".request.json").write_text(json.dumps(request_record, ensure_ascii=False, indent=2))

        try:
            response = self.stub.SendGrpcRequest(request, timeout=self.timeout)
            result = {
                "label": case.label,
                "command": command_name(case.command),
                "ok": response.header.status == ptsl_pb2.TStatus_Completed,
                "request_path": str(prefix.with_suffix(".request.json")),
                "response": response_record(response),
            }
        except Exception as exc:
            result = {
                "label": case.label,
                "command": command_name(case.command),
                "ok": False,
                "request_path": str(prefix.with_suffix(".request.json")),
                "exception_type": type(exc).__name__,
                "exception": str(exc),
                "traceback": traceback.format_exc(),
            }

        prefix.with_suffix(".response.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        return result


def make_probe_audio(path: Path, sample_rate: int = 48_000, seconds: float = 0.25) -> None:
    frame_count = int(sample_rate * seconds)
    amplitude = int(0.2 * ((1 << 23) - 1))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(3)
        handle.setframerate(sample_rate)
        for index in range(frame_count):
            sample = int(amplitude * math.sin(2 * math.pi * 440 * index / sample_rate))
            frame = sample.to_bytes(3, byteorder="little", signed=True) * 2
            handle.writeframesraw(frame)


def completed(result: dict[str, Any]) -> bool:
    return bool(result.get("ok"))


def response_body(result: dict[str, Any]) -> Any:
    response = result.get("response")
    if not isinstance(response, dict):
        return None
    return response.get("body")


def register(probe: Stage0Probe, company_name: str, application_name: str) -> tuple[str, dict[str, Any]]:
    result = probe.send(
        ProbeCase(
            label="register_connection",
            command=ptsl_pb2.CId_RegisterConnection,
            body={"company_name": company_name, "application_name": application_name},
        )
    )
    body = response_body(result)
    session_id = body.get("session_id", "") if isinstance(body, dict) else ""
    return session_id, result


def get_track_id_by_name(probe: Stage0Probe, session_id: str, track_name: str) -> tuple[str, dict[str, Any]]:
    result = probe.send(
        ProbeCase(
            label=f"get_track_list_after_{safe_label(track_name)}",
            command=ptsl_pb2.CId_GetTrackList,
            session_id=session_id,
            body={
                "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
                "is_filter_list_additive": True,
                "pagination_request": {"limit": 0, "offset": 0},
            },
        )
    )
    body = response_body(result)
    tracks = body.get("track_list", []) if isinstance(body, dict) else []
    for track in tracks:
        if isinstance(track, dict) and track.get("name") == track_name and track.get("id"):
            return str(track["id"]), result
    return "", result


def run_stage0(args: argparse.Namespace) -> dict[str, Any]:
    target = f"{args.host}:{args.port}"
    channel = grpc.insecure_channel(target)
    grpc.channel_ready_future(channel).result(timeout=args.timeout)
    stub = ptsl_pb2_grpc.PTSLStub(channel)

    run_id = args.run_id or utc_stamp()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    reference_path = args.reference_path
    reference_path.parent.mkdir(parents=True, exist_ok=True)

    probe = Stage0Probe(stub, tuple(args.version), args.timeout, out_dir, run_id)
    session_id, registration = register(probe, args.company_name, args.application_name)
    if not session_id:
        raise RuntimeError("RegisterConnection did not return session_id.")

    results: dict[str, Any] = {
        "run_id": run_id,
        "target": target,
        "tmp_log_glob": str(out_dir / f"mixprep_stage0_ptsl_{run_id}_*.json"),
        "registration": registration,
        "steps": [],
        "successful_payloads": {},
    }

    host_ready = probe.send(ProbeCase("host_ready_check", ptsl_pb2.CId_HostReadyCheck, session_id=session_id))
    version = probe.send(ProbeCase("get_ptsl_version", ptsl_pb2.CId_GetPTSLVersion, session_id=session_id))
    results["steps"].extend([host_ready, version])

    created_track_id = ""
    created_signalpath_id = ""
    track_name = f"MixPrep_Stage0_RF_{run_id}"
    signalpath_name = f"MixPrep_Stage0_Bus_{run_id}"
    audio_path = out_dir / f"mixprep_stage0_import_{run_id}.wav"
    make_probe_audio(audio_path)

    try:
        create_tracks_body = {
            "number_of_tracks": 1,
            "track_name": track_name,
            "track_format": "TFormat_Stereo",
            "track_type": "TType_RoutingFolder",
            "track_timebase": "TTimebase_Samples",
            "insertion_point_position": "TIPoint_Last",
        }
        create_track = probe.send(
            ProbeCase("create_routing_folder_track", ptsl_pb2.CId_CreateNewTracks, create_tracks_body, session_id)
        )
        results["steps"].append(create_track)
        if completed(create_track):
            results["successful_payloads"]["CId_CreateNewTracks.routing_folder"] = create_tracks_body
            body = response_body(create_track)
            ids = body.get("created_track_ids", []) if isinstance(body, dict) else []
            created_track_id = str(ids[0]) if ids else ""
            if not created_track_id:
                created_track_id, lookup_result = get_track_id_by_name(probe, session_id, track_name)
                results["steps"].append(lookup_result)

        create_signal_body = {
            "signalpath_name": signalpath_name,
            "signalpath_type": "SPType_Bus",
            "signalpath_format": "SFormat_Stereo",
        }
        create_signal = probe.send(
            ProbeCase("create_stereo_bus_signal_path", ptsl_pb2.CId_CreateSignalPath, create_signal_body, session_id)
        )
        results["steps"].append(create_signal)
        if completed(create_signal):
            results["successful_payloads"]["CId_CreateSignalPath.stereo_bus"] = create_signal_body
            body = response_body(create_signal)
            info = body.get("signalpath_info") if isinstance(body, dict) else None
            created_signalpath_id = str(info.get("id", "")) if isinstance(info, dict) else ""

        if created_track_id and created_signalpath_id:
            set_output_body = {
                "track_ids": [created_track_id],
                "track_names": [],
                "signalpath_ids": [created_signalpath_id],
            }
            set_output = probe.send(
                ProbeCase(
                    "set_track_main_output_assignment",
                    ptsl_pb2.CId_SetTrackMainOutputAssignments,
                    set_output_body,
                    session_id,
                )
            )
            results["steps"].append(set_output)
            if completed(set_output):
                results["successful_payloads"]["CId_SetTrackMainOutputAssignments.by_track_id"] = set_output_body

            verify_output = probe.send(
                ProbeCase(
                    "verify_track_main_output_assignment",
                    ptsl_pb2.CId_GetTrackMainOutputAssignments,
                    {"track_ids": [created_track_id]},
                    session_id,
                )
            )
            results["steps"].append(verify_output)

        import_body = {
            "file_list": [str(audio_path)],
            "audio_operations": "AOperations_AddAudio",
            "destination_path": "",
        }
        import_audio = probe.send(
            ProbeCase("import_audio_to_clip_list", ptsl_pb2.CId_ImportAudioToClipList, import_body, session_id)
        )
        results["steps"].append(import_audio)
        if completed(import_audio):
            results["successful_payloads"]["CId_ImportAudioToClipList.add_audio"] = import_body

    finally:
        cleanup: list[dict[str, Any]] = []
        if created_track_id:
            cleanup.append(
                probe.send(
                    ProbeCase(
                        "cleanup_delete_created_track",
                        ptsl_pb2.CId_DeleteTracks,
                        {
                            "track_ids": [created_track_id],
                            "track_names": [],
                            "delete_track_behavior_options": {
                                "keep_folder_members": True,
                                "keep_alternate_playlists": False,
                                "coalesce_automation": False,
                            },
                        },
                        session_id,
                    )
                )
            )
        if created_signalpath_id:
            cleanup.append(
                probe.send(
                    ProbeCase(
                        "cleanup_delete_created_signal_path",
                        ptsl_pb2.CId_DeleteSignalPaths,
                        {"signalpath_ids": [created_signalpath_id]},
                        session_id,
                    )
                )
            )
        results["cleanup"] = cleanup

    summary_path = out_dir / f"mixprep_stage0_ptsl_{run_id}_summary.json"
    summary_path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    results["summary_path"] = str(summary_path)

    reference = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "source_summary": str(summary_path),
        "notes": [
            "Payloads are captured from successful Stage 0 mutating probes.",
            "IDs and file paths are run-specific examples; preset encoders should substitute generated names and resolved IDs.",
        ],
        "payloads": results["successful_payloads"],
    }
    reference_path.write_text(json.dumps(reference, ensure_ascii=False, indent=2))
    results["reference_path"] = str(reference_path)
    return results


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe Stage 0 mutating PTSL commands.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=31416)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--company-name", default="MixPrep")
    parser.add_argument("--application-name", default="MixPrep Stage0 Mutating Probe")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--reference-path", type=Path, default=DEFAULT_REFERENCE_PATH)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--version", nargs=3, type=int, default=DEFAULT_CLIENT_VERSION, metavar=("MAJOR", "MINOR", "REV"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    try:
        results = run_stage0(args)
    except Exception as exc:
        run_id = args.run_id or utc_stamp()
        args.out_dir.mkdir(parents=True, exist_ok=True)
        failure_path = args.out_dir / f"mixprep_stage0_ptsl_{run_id}_connection_failure.json"
        failure_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "target": f"{args.host}:{args.port}",
                    "ok": False,
                    "failure_phase": "connect_or_register",
                    "exception_type": type(exc).__name__,
                    "exception": str(exc),
                    "traceback": traceback.format_exc(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        print(f"Stage 0 PTSL probe failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        print(f"Failure record: {failure_path}", file=sys.stderr)
        return 1

    print(json.dumps({key: results[key] for key in ("run_id", "tmp_log_glob", "summary_path", "reference_path")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
