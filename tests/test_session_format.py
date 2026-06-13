from __future__ import annotations

from typing import Any

from mixprep.session_format import (
    format_session_audio_requirement,
    parse_numeric_setting,
    validate_session_audio_format,
)


class FakeClient:
    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, method: str, body: dict[str, Any] | None = None, **_: Any) -> Any:
        self.calls.append((method, body or {}))
        return self.responses.get(method, {})


def test_parse_numeric_setting_accepts_ptsl_enums_and_plain_text() -> None:
    assert parse_numeric_setting("SR_48000") == 48000
    assert parse_numeric_setting("BitDepth_24") == 24
    assert parse_numeric_setting("24-bit") == 24
    assert parse_numeric_setting(96_000) == 96_000
    assert parse_numeric_setting(None) is None


def test_validate_session_audio_format_reports_ok() -> None:
    client = FakeClient(
        {
            "CId_GetSessionSampleRate": {"sample_rate": "SR_48000"},
            "CId_GetSessionBitDepth": {"current_setting": "BitDepth_24"},
        }
    )

    result = validate_session_audio_format(client)

    assert result.ok is True
    assert result.sample_rate == 48_000
    assert result.bit_depth == 24
    assert result.issues == ()
    assert [method for method, _body in client.calls] == ["CId_GetSessionSampleRate", "CId_GetSessionBitDepth"]


def test_validate_session_audio_format_reports_mismatch() -> None:
    client = FakeClient(
        {
            "CId_GetSessionSampleRate": {"sample_rate": "SR_44100"},
            "CId_GetSessionBitDepth": {"current_setting": "BitDepth_16"},
        }
    )

    result = validate_session_audio_format(client)

    assert result.ok is False
    assert result.sample_rate == 44_100
    assert result.bit_depth == 16
    assert result.issues == ("sample_rate=44100 expected=48000", "bit_depth=16 expected=24")


def test_format_session_audio_requirement_is_compact() -> None:
    assert format_session_audio_requirement(48_000, 24) == "48kHz/24-bit"
