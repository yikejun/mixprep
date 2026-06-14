from __future__ import annotations

from pathlib import Path

import pytest

from mixprep.config import ConfigError
from mixprep.template_presets import TemplatePreset, load_template_presets, validate_template_presets


def test_load_template_presets_from_default_config() -> None:
    presets = load_template_presets("presets/session_templates.yaml")

    assert set(presets) == {"pop", "classical", "atmos"}
    assert isinstance(presets["pop"], TemplatePreset)
    assert presets["pop"].template_file == "pop.ptx"
    assert presets["pop"].template_path == Path.cwd() / "templates" / "pop.ptx"
    assert presets["pop"].track_build_specs.targets["drums"].folder == "Drum"
    assert presets["pop"].track_build_specs.targets["drums"].reference_track == "OH"


def test_load_template_presets_can_require_files(tmp_path: Path) -> None:
    config = tmp_path / "templates.yaml"
    config.write_text(
        """
templates_dir: .
presets:
  missing:
    display_name: Missing
    template_file: missing.ptx
    track_build_specs:
      folders:
        - name: Music_Bus
          format: TFormat_Stereo
      targets:
        music:
          folder: Music_Bus
          format: TFormat_Stereo
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="Template file not found"):
        load_template_presets(config, require_files=True)


def test_validate_template_presets_accepts_templates_dir_override(tmp_path: Path) -> None:
    template_file = tmp_path / "custom.ptx"
    template_file.write_bytes(b"placeholder")

    presets = validate_template_presets(
        {
            "templates_dir": "ignored",
            "presets": {
                "Custom": {
                    "display_name": "Custom",
                    "template_file": "custom.ptx",
                    "track_build_specs": {
                        "folders": [{"name": "Music_Bus", "format": "TFormat_Stereo"}],
                        "targets": {
                            "music": {
                                "folder": "Music_Bus",
                                "format": "TFormat_Stereo",
                            }
                        },
                    },
                }
            },
        },
        templates_dir=tmp_path,
        require_files=True,
    )

    assert presets["custom"].template_path == template_file
    assert presets["custom"].template_exists


def test_load_template_presets_prefers_config_relative_templates(tmp_path: Path, monkeypatch) -> None:
    work_dir = tmp_path / "work"
    config_dir = tmp_path / "config"
    config_templates = config_dir / "templates"
    work_templates = work_dir / "templates"
    config_templates.mkdir(parents=True)
    work_templates.mkdir(parents=True)
    config_template = config_templates / "custom.ptx"
    config_template.write_bytes(b"config")
    (work_templates / "custom.ptx").write_bytes(b"work")
    config = config_dir / "templates.yaml"
    config.write_text(
        """
templates_dir: templates
presets:
  custom:
    display_name: Custom
    template_file: custom.ptx
    track_build_specs:
      folders:
        - name: Music_Bus
          format: TFormat_Stereo
      targets:
        music:
          folder: Music_Bus
          format: TFormat_Stereo
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.chdir(work_dir)

    presets = load_template_presets(config, require_files=True)

    assert presets["custom"].template_path == config_template


def test_validate_template_presets_rejects_missing_build_specs() -> None:
    with pytest.raises(ConfigError, match="track_build_specs"):
        validate_template_presets(
            {
                "templates_dir": "templates",
                "presets": {
                    "pop": {
                        "display_name": "Pop",
                        "template_file": "pop.ptx",
                    }
                },
            }
        )
