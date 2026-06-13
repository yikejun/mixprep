"""Session audio-format preflight helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from mixprep.pt_sdk import PtClient, PtError


EXPECTED_SESSION_SAMPLE_RATE = 48_000
EXPECTED_SESSION_BIT_DEPTH = 24


@dataclass(frozen=True)
class SessionFormatCheck:
    """Result of checking the active Pro Tools session audio format."""

    expected_sample_rate: int
    expected_bit_depth: int
    sample_rate: int | None
    bit_depth: int | None
    ok: bool
    issues: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "expected_sample_rate": self.expected_sample_rate,
            "expected_bit_depth": self.expected_bit_depth,
            "sample_rate": self.sample_rate,
            "bit_depth": self.bit_depth,
            "ok": self.ok,
            "issues": list(self.issues),
        }


def read_session_sample_rate(client: PtClient) -> int | None:
    """Read the active session sample rate through PTSL."""
    response = _optional_call(client, "CId_GetSessionSampleRate", {})
    if isinstance(response, Mapping):
        value = response.get("sample_rate") or response.get("current_setting")
        return parse_numeric_setting(value)
    return None


def read_session_bit_depth(client: PtClient) -> int | None:
    """Read the active session bit depth through PTSL."""
    response = _optional_call(client, "CId_GetSessionBitDepth", {})
    if isinstance(response, Mapping):
        value = response.get("bit_depth") or response.get("current_setting")
        return parse_numeric_setting(value)
    return None


def validate_session_audio_format(
    client: PtClient,
    *,
    expected_sample_rate: int = EXPECTED_SESSION_SAMPLE_RATE,
    expected_bit_depth: int = EXPECTED_SESSION_BIT_DEPTH,
) -> SessionFormatCheck:
    """Check that the active session matches MixPrep's required audio format."""
    sample_rate = read_session_sample_rate(client)
    bit_depth = read_session_bit_depth(client)
    issues: list[str] = []

    if sample_rate != expected_sample_rate:
        issues.append(f"sample_rate={sample_rate or 'unknown'} expected={expected_sample_rate}")
    if bit_depth != expected_bit_depth:
        issues.append(f"bit_depth={bit_depth or 'unknown'} expected={expected_bit_depth}")

    return SessionFormatCheck(
        expected_sample_rate=expected_sample_rate,
        expected_bit_depth=expected_bit_depth,
        sample_rate=sample_rate,
        bit_depth=bit_depth,
        ok=not issues,
        issues=tuple(issues),
    )


def parse_numeric_setting(value: Any) -> int | None:
    """Extract numeric settings from PTSL enum-like values such as SR_48000."""
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        digits = "".join(char for char in value if char.isdigit())
        if digits:
            return int(digits)
    return None


def format_session_audio_requirement(sample_rate: int, bit_depth: int) -> str:
    """Return a concise human-readable session format requirement."""
    return f"{sample_rate // 1000 if sample_rate % 1000 == 0 else sample_rate}kHz/{bit_depth}-bit"


def _optional_call(client: PtClient, method: str, body: Mapping[str, Any]) -> Any:
    try:
        return client.call(method, dict(body))
    except PtError:
        return None
