from __future__ import annotations

from pathlib import Path

import pytest

from mixprep.config import ConfigError, Preset, load_preset, validate_preset


def test_load_default_preset() -> None:
    preset = load_preset(Path("presets/default.yaml"))

    assert isinstance(preset, Preset)
    assert preset.name == "Default MixPrep Preset"
    assert preset.track_colors["drums"] == "red"
    assert preset.track_colors["lead vocal"] == "rose"


def test_validate_preset_normalizes_instrument_keys() -> None:
    preset = validate_preset(
        {
            "name": "Studio",
            "track_colors": {
                " Drums ": " Red ",
            },
        }
    )

    assert preset.track_colors == {"drums": "Red"}


def test_load_preset_rejects_missing_file() -> None:
    with pytest.raises(ConfigError, match="Preset file not found"):
        load_preset("presets/missing.yaml")


def test_validate_preset_rejects_invalid_shape() -> None:
    with pytest.raises(ConfigError, match="must be a YAML mapping"):
        validate_preset(["not", "a", "mapping"])


def test_validate_preset_rejects_empty_track_colors() -> None:
    with pytest.raises(ConfigError, match="non-empty 'track_colors'"):
        validate_preset({"name": "Bad", "track_colors": {}})
