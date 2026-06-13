"""Preset loading and validation for MixPrep."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml


class ConfigError(ValueError):
    """Raised when a preset cannot be loaded or validated."""


@dataclass(frozen=True)
class Preset:
    """Validated MixPrep preset."""

    name: str
    track_colors: dict[str, str]


def load_preset(path: str | Path) -> Preset:
    """Load and validate a YAML preset file.

    Args:
        path: Path to a YAML file.

    Returns:
        A validated preset.

    Raises:
        ConfigError: If the file cannot be read, parsed, or validated.
    """
    preset_path = Path(path)
    try:
        raw = yaml.safe_load(preset_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Preset file not found: {preset_path}") from exc
    except OSError as exc:
        raise ConfigError(f"Could not read preset file {preset_path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in preset file {preset_path}: {exc}") from exc

    return validate_preset(raw, source=str(preset_path))


def validate_preset(raw: Any, *, source: str = "<memory>") -> Preset:
    """Validate raw preset data loaded from YAML."""
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Preset {source} must be a YAML mapping.")

    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"Preset {source} must define a non-empty string 'name'.")

    track_colors = raw.get("track_colors")
    if not isinstance(track_colors, Mapping) or not track_colors:
        raise ConfigError(f"Preset {source} must define a non-empty 'track_colors' mapping.")

    validated_colors: dict[str, str] = {}
    for instrument, color in track_colors.items():
        if not isinstance(instrument, str) or not instrument.strip():
            raise ConfigError(f"Preset {source} contains an invalid instrument name.")
        if not isinstance(color, str) or not color.strip():
            raise ConfigError(f"Preset {source} contains an invalid color for '{instrument}'.")
        validated_colors[instrument.strip().lower()] = color.strip()

    return Preset(name=name.strip(), track_colors=validated_colors)
