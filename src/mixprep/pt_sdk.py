"""Mockable Pro Tools Scripting SDK abstraction.

The real Pro Tools SDK is only available when Pro Tools is installed and running.
This module keeps all SDK-specific behavior behind a small injectable interface so
the rest of MixPrep can be tested without a live Pro Tools process.
"""

from __future__ import annotations

import json
import socket
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep
from typing import Any, Protocol

import grpc


class PtError(RuntimeError):
    """Base exception for Pro Tools client errors."""


class PtConnectionError(PtError):
    """Raised when MixPrep cannot connect to Pro Tools."""


class PtSessionUnavailableError(PtError):
    """Raised when an operation requires an active Pro Tools session."""


class PtCommandError(PtError):
    """Raised when a PTSL command completes with a failed task status."""


class PtSdkAdapter(Protocol):
    """Protocol implemented by concrete Pro Tools SDK adapters."""

    def connect(self) -> None:
        """Open a connection to Pro Tools."""

    def is_connected(self) -> bool:
        """Return whether the SDK adapter is connected."""

    def get_active_session(self) -> Any | None:
        """Return the active session object, or None if no session is open."""

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Call a named SDK method."""


@dataclass(frozen=True)
class PtCommandLogEntry:
    """One PTSL command request/response summary."""

    method: str
    ok: bool
    request_body: dict[str, Any]
    response_body: dict[str, Any] | None = None
    error_body: dict[str, Any] | None = None
    duration_seconds: float = 0.0
    exception: str | None = None

    @property
    def warnings(self) -> list[dict[str, Any]]:
        errors = (self.error_body or {}).get("errors", [])
        if not isinstance(errors, list):
            return []
        return [item for item in errors if isinstance(item, dict) and item.get("is_warning")]

    @property
    def errors(self) -> list[dict[str, Any]]:
        errors = (self.error_body or {}).get("errors", [])
        if not isinstance(errors, list):
            return []
        return [item for item in errors if isinstance(item, dict) and not item.get("is_warning")]


class PtslGrpcAdapter:
    """PTSL gRPC adapter backed by the generated Pro Tools protobuf client."""

    client_version = 2026
    client_version_minor = 4
    client_version_revision = 0

    def __init__(
        self,
        *,
        host: str = "localhost",
        port: int = 31416,
        timeout_seconds: float = 10.0,
        company_name: str = "MixPrep",
        application_name: str = "MixPrep",
        preflight_tcp: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout_seconds = timeout_seconds
        self.company_name = company_name
        self.application_name = application_name
        self.preflight_tcp = preflight_tcp
        self.target = f"{host}:{port}"
        self.channel: grpc.Channel | None = None
        self.stub: Any | None = None
        self.session_id = ""
        self.command_log: list[PtCommandLogEntry] = []

        gen_dir = Path(__file__).resolve().parent / "ptsl_gen"
        if str(gen_dir) not in sys.path:
            sys.path.insert(0, str(gen_dir))
        import PTSL_pb2 as ptsl_pb2  # type: ignore[import-not-found]
        import PTSL_pb2_grpc as ptsl_pb2_grpc  # type: ignore[import-not-found]

        self._ptsl_pb2 = ptsl_pb2
        self._ptsl_pb2_grpc = ptsl_pb2_grpc

    def connect(self) -> None:
        """Open the gRPC channel and register a PTSL connection."""
        if self.is_connected():
            return
        if self.preflight_tcp:
            _check_tcp_connectivity(self.host, self.port, self.timeout_seconds)
        self.channel = grpc.insecure_channel(self.target)
        try:
            grpc.channel_ready_future(self.channel).result(timeout=self.timeout_seconds)
        except grpc.FutureTimeoutError as exc:
            raise PtConnectionError(
                f"PTSL TCP port is reachable at {self.target}, but the gRPC channel did not become ready. "
                "Pro Tools may need its Scripting SDK service reset, or the local environment may be blocking "
                "gRPC over the loopback connection."
            ) from exc

        self.stub = self._ptsl_pb2_grpc.PTSLStub(self.channel)
        registration = self.call(
            "CId_RegisterConnection",
            {"company_name": self.company_name, "application_name": self.application_name},
        )
        session_id = registration.get("session_id") if isinstance(registration, dict) else None
        if not isinstance(session_id, str) or not session_id:
            raise PtConnectionError("PTSL RegisterConnection completed without returning session_id.")
        self.session_id = session_id

    def is_connected(self) -> bool:
        """Return whether the adapter has a registered PTSL session id."""
        return bool(self.stub is not None and self.session_id)

    def get_active_session(self) -> Any | None:
        """Return active session metadata, or None if Pro Tools has no open session."""
        try:
            return self.call("CId_GetSessionName")
        except PtError:
            return None

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Send a named PTSL command and return the decoded JSON response body."""
        if self.stub is None and method != "CId_RegisterConnection":
            self.connect()
        if self.stub is None:
            raise PtConnectionError("PTSL stub is not initialized.")

        body = _body_from_args(args, kwargs)
        command = getattr(self._ptsl_pb2, method, None)
        if command is None:
            raise PtError(f"Unknown PTSL command '{method}'.")

        request = self._ptsl_pb2.Request(
            header=self._ptsl_pb2.RequestHeader(
                task_id=str(uuid.uuid4()),
                command=command,
                version=self.client_version,
                version_minor=self.client_version_minor,
                version_revision=self.client_version_revision,
                session_id="" if method == "CId_RegisterConnection" else self.session_id,
            ),
            request_body_json=_json_dumps(body),
        )

        started = monotonic()
        try:
            response = self.stub.SendGrpcRequest(request, timeout=self.timeout_seconds)
        except Exception as exc:
            self.command_log.append(
                PtCommandLogEntry(
                    method=method,
                    ok=False,
                    request_body=body,
                    duration_seconds=monotonic() - started,
                    exception=str(exc),
                )
            )
            raise PtError(f"PTSL command '{method}' failed: {exc}") from exc

        response_body = _json_loads(response.response_body_json)
        error_body = _json_loads(response.response_error_json)
        ok = response.header.status == self._ptsl_pb2.TStatus_Completed
        self.command_log.append(
            PtCommandLogEntry(
                method=method,
                ok=ok,
                request_body=body,
                response_body=response_body,
                error_body=error_body,
                duration_seconds=monotonic() - started,
            )
        )
        if not ok:
            status = self._ptsl_pb2.TaskStatus.Name(response.header.status)
            raise PtCommandError(f"{method} returned {status}: {json.dumps(error_body, ensure_ascii=False)}")
        return response_body


class UnavailablePtSdkAdapter:
    """Fallback adapter used if the generated PTSL client cannot be imported."""

    def connect(self) -> None:
        """Attempt to connect to Pro Tools.

        Raises:
            PtConnectionError: Always, until the real SDK adapter is implemented.
        """
        raise PtConnectionError("Pro Tools Scripting SDK adapter is not available.")

    def is_connected(self) -> bool:
        """Return False because no real SDK is wired up yet."""
        return False

    def get_active_session(self) -> None:
        """Return None because no real SDK is wired up yet."""
        return None

    def call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Reject SDK calls until a real adapter is supplied."""
        raise PtConnectionError(f"Cannot call SDK method '{method}': adapter is not available.")


@dataclass
class PtClient:
    """Small wrapper around Pro Tools Scripting SDK calls.

    Args:
        adapter: SDK adapter. Tests can pass a fake object implementing
            :class:`PtSdkAdapter`.
        timeout_seconds: Maximum time to wait for a connection.
        retry_interval_seconds: Delay between connection attempts.
    """

    adapter: PtSdkAdapter | None = None
    host: str = "localhost"
    port: int = 31416
    timeout_seconds: float = 5.0
    retry_interval_seconds: float = 0.1

    def __post_init__(self) -> None:
        if self.timeout_seconds < 0:
            raise ValueError("timeout_seconds must be non-negative.")
        if self.retry_interval_seconds <= 0:
            raise ValueError("retry_interval_seconds must be positive.")
        if self.adapter is None:
            try:
                self.adapter = PtslGrpcAdapter(host=self.host, port=self.port, timeout_seconds=self.timeout_seconds)
            except Exception:
                self.adapter = UnavailablePtSdkAdapter()

    def connect(self) -> None:
        """Connect to Pro Tools, retrying until the timeout expires.

        Raises:
            PtConnectionError: If no connection can be established in time.
        """
        assert self.adapter is not None
        deadline = monotonic() + self.timeout_seconds
        last_error: Exception | None = None

        while True:
            try:
                self.adapter.connect()
                if self.adapter.is_connected():
                    return
                last_error = PtConnectionError("SDK adapter did not report an active connection.")
            except PtError as exc:
                last_error = exc
            except Exception as exc:  # pragma: no cover - defensive wrapper for third-party SDKs.
                last_error = exc

            if monotonic() >= deadline:
                message = "Timed out connecting to Pro Tools."
                if last_error is not None:
                    message = f"{message} Last error: {last_error}"
                raise PtConnectionError(message) from last_error
            sleep(self.retry_interval_seconds)

    def is_session_available(self) -> bool:
        """Return whether Pro Tools is connected and has an active session."""
        assert self.adapter is not None
        if not self.adapter.is_connected():
            self.connect()
        return self.adapter.get_active_session() is not None

    def require_session(self) -> Any:
        """Return the active session or raise if none is available."""
        assert self.adapter is not None
        if not self.adapter.is_connected():
            self.connect()
        if isinstance(self.adapter, PtslGrpcAdapter):
            return {"session_id": self.adapter.session_id}
        session = self.adapter.get_active_session()
        if session is None:
            raise PtSessionUnavailableError("No active Pro Tools session is available.")
        return session

    def call(self, method: str, *args: Any, require_session: bool = True, **kwargs: Any) -> Any:
        """Call a Pro Tools SDK method through the configured adapter."""
        assert self.adapter is not None
        if require_session:
            self.require_session()
        elif not self.adapter.is_connected():
            self.connect()

        try:
            return self.adapter.call(method, *args, **kwargs)
        except PtError:
            raise
        except Exception as exc:  # pragma: no cover - defensive wrapper for third-party SDKs.
            raise PtError(f"SDK method '{method}' failed: {exc}") from exc


def _body_from_args(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    if args:
        first = args[0]
        if isinstance(first, dict):
            return dict(first)
        raise PtError(f"PTSL command body must be a mapping, got {type(first).__name__}.")
    return dict(kwargs)


def _check_tcp_connectivity(host: str, port: int, timeout_seconds: float) -> None:
    """Verify that the local PTSL TCP port is reachable before gRPC waits."""
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return
    except PermissionError as exc:
        raise PtConnectionError(
            f"Local TCP connection to PTSL at {host}:{port} was denied by OS or sandbox permissions. "
            "Pro Tools may be listening, but this process is not allowed to open the loopback socket."
        ) from exc
    except TimeoutError as exc:
        raise PtConnectionError(f"Timed out opening TCP connection to PTSL at {host}:{port}.") from exc
    except OSError as exc:
        raise PtConnectionError(
            f"Could not open TCP connection to PTSL at {host}:{port}: {exc}. "
            "Check that Pro Tools is running and Pro Tools Scripting SDK is enabled."
        ) from exc


def _json_dumps(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _json_loads(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    parsed = json.loads(raw)
    return parsed if isinstance(parsed, dict) else {"value": parsed}
