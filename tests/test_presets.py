from __future__ import annotations

from pathlib import Path

import pytest

from mixprep.config import ConfigError
from mixprep.presets import MixPrepPreset, load_mixprep_preset, validate_mixprep_preset


def test_load_default_structured_preset_without_template() -> None:
    preset = load_mixprep_preset("presets/default.yaml")

    assert isinstance(preset, MixPrepPreset)
    assert preset.key == "default"
    assert not preset.has_template
    assert preset.classification_rules
    assert preset.track_colors["lead vocal"] == "rose"


@pytest.mark.parametrize("name", ["pop", "classical", "atmos"])
def test_load_template_backed_presets(name: str) -> None:
    preset = load_mixprep_preset(f"presets/{name}.yaml", require_template=True)

    assert preset.key == name
    assert preset.template_path == Path.cwd() / "templates" / f"{name}.ptx"
    assert preset.template_exists
    assert preset.track_templates
    assert preset.signal_paths


def test_load_pop_signalpath_mapping() -> None:
    preset = load_mixprep_preset("presets/pop.yaml")

    route = preset.signal_paths["0x300000aa"]
    assert route.destination_track == "INS"
    assert "Drum" in route.tracks
    assert "EGTA_Delay" in route.tracks


def test_validate_rejects_invalid_signalpath_id() -> None:
    with pytest.raises(ConfigError, match="signalpath_id"):
        validate_mixprep_preset(
            {
                "key": "bad",
                "name": "Bad",
                "track_templates": {
                    "music": {
                        "destination_track": "Music",
                        "tracks": ["Music"],
                    }
                },
                "known_routing": {
                    "signal_paths": {
                        "not-hex": {
                            "label": "Bad",
                            "tracks": ["Music"],
                        }
                    }
                },
            }
        )
