from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest

from mixprep.pt_sdk import PtClient, PtConnectionError, _check_tcp_connectivity


def test_tcp_preflight_reports_permission_error(monkeypatch) -> None:
    def denied(*args, **kwargs):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(socket, "create_connection", denied)

    with pytest.raises(PtConnectionError, match="denied by OS or sandbox permissions"):
        _check_tcp_connectivity("127.0.0.1", 31416, 1.0)


def test_tcp_preflight_reports_unreachable_port(monkeypatch) -> None:
    def refused(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(socket, "create_connection", refused)

    with pytest.raises(PtConnectionError, match="Could not open TCP connection"):
        _check_tcp_connectivity("127.0.0.1", 31416, 1.0)


def test_tcp_preflight_closes_successful_socket(monkeypatch) -> None:
    closed = {"value": False}

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            closed["value"] = True

    monkeypatch.setattr(socket, "create_connection", lambda *args, **kwargs: FakeSocket())

    _check_tcp_connectivity("127.0.0.1", 31416, 1.0)

    assert closed["value"] is True


def test_pt_client_passes_host_and_port_to_default_adapter(monkeypatch) -> None:
    created = {}

    class FakeAdapter:
        def __init__(self, **kwargs):
            created.update(kwargs)

        def connect(self):
            pass

        def is_connected(self):
            return True

        def get_active_session(self):
            return {"session_name": "Song"}

        def call(self, method, *args, **kwargs):
            return {}

    monkeypatch.setattr("mixprep.pt_sdk.PtslGrpcAdapter", FakeAdapter)

    client = PtClient(host="127.0.0.1", port=31417, timeout_seconds=12)

    assert client.is_session_available() is True
    assert created["host"] == "127.0.0.1"
    assert created["port"] == 31417
    assert created["timeout_seconds"] == 12
