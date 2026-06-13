"""Named strip-silence preset loading and validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from mixprep.config import ConfigError


@dataclass(frozen=True)
class StripSilencePreset:
    """Validated strip-silence parameters."""

    name: str
    threshold_db: float
    fade_ms: float
    min_clip_ms: float

    @property
    def fade_preset_name(self) -> str:
        """Return the Pro Tools fade preset label for this preset."""
        return f"MixPrep {self.fade_ms:g}ms"


STRIP_SILENCE_PRESETS: Mapping[str, StripSilencePreset] = {
    "drums": StripSilencePreset("drums", threshold_db=-58.0, fade_ms=5.0, min_clip_ms=500.0),
    "vocals": StripSilencePreset("vocals", threshold_db=-60.0, fade_ms=10.0, min_clip_ms=500.0),
    "guitars": StripSilencePreset("guitars", threshold_db=-55.0, fade_ms=8.0, min_clip_ms=300.0),
    "conservative": StripSilencePreset(
        "conservative",
        threshold_db=-72.0,
        fade_ms=20.0,
        min_clip_ms=100.0,
    ),
}


def load_strip_silence_preset(name: str) -> StripSilencePreset:
    """Load a named strip-silence preset."""
    key = name.strip().lower()
    preset = STRIP_SILENCE_PRESETS.get(key)
    if preset is None:
        valid = ", ".join(sorted(STRIP_SILENCE_PRESETS))
        raise ConfigError(f"Unknown strip-silence preset '{name}'. Valid presets: {valid}.")
    validate_strip_silence_preset(preset)
    return preset


def validate_strip_silence_preset(preset: StripSilencePreset) -> None:
    """Validate strip-silence preset values."""
    if preset.threshold_db >= 0:
        raise ConfigError(f"Strip-silence preset '{preset.name}' threshold_db must be below 0.")
    if preset.fade_ms < 0:
        raise ConfigError(f"Strip-silence preset '{preset.name}' fade_ms must be non-negative.")
    if preset.min_clip_ms <= 0:
        raise ConfigError(f"Strip-silence preset '{preset.name}' min_clip_ms must be positive.")
