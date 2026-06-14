"""Preset-backed session layout loading for MixPrep."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

import yaml

from mixprep.config import ConfigError


DEFAULT_TEMPLATE_CONFIG = Path("presets/session_templates.yaml")


@dataclass(frozen=True)
class FolderBuildSpec:
    """A legacy/template route group used for preset documentation."""

    name: str
    format: str
    output: str | None = None


@dataclass(frozen=True)
class TrackTargetSpec:
    """A semantic audio target routed into an existing template path."""

    role: str
    folder: str
    format: str
    reference_track: str | None = None
    signalpath_id: str | None = None


@dataclass(frozen=True)
class TrackBuildSpecs:
    """Complete preset-defined track and routing-folder structure."""

    folders: tuple[FolderBuildSpec, ...]
    targets: dict[str, TrackTargetSpec]
    main_output: str = "Main Out"


@dataclass(frozen=True)
class TemplatePreset:
    """A Pro Tools session preset with a configured track build structure."""

    key: str
    display_name: str
    template_path: Path
    template_file: str
    template_group: str | None
    template_name: str | None
    open_mode: str
    track_build_specs: TrackBuildSpecs

    @property
    def template_exists(self) -> bool:
        """Return whether the configured template file currently exists."""
        return self.template_path.exists()


def load_template_presets(
    config_path: str | Path = DEFAULT_TEMPLATE_CONFIG,
    *,
    templates_dir: str | Path | None = None,
    require_files: bool = False,
) -> dict[str, TemplatePreset]:
    """Load configured session presets.

    Args:
        config_path: YAML file describing preset-backed session layouts.
        templates_dir: Optional directory override for legacy `.ptx` paths.
        require_files: When true, every configured template path must exist.

    Raises:
        ConfigError: If the config cannot be read or is malformed.
    """
    path = Path(config_path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Template preset config not found: {path}") from exc
    except OSError as exc:
        raise ConfigError(f"Could not read template preset config {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in template preset config {path}: {exc}") from exc

    return validate_template_presets(
        raw,
        source=str(path),
        config_dir=path.parent,
        templates_dir=templates_dir,
        require_files=require_files,
    )


def validate_template_presets(
    raw: Any,
    *,
    source: str = "<memory>",
    config_dir: Path = Path("."),
    templates_dir: str | Path | None = None,
    require_files: bool = False,
) -> dict[str, TemplatePreset]:
    """Validate raw template preset data loaded from YAML."""
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Template preset config {source} must be a YAML mapping.")

    configured_templates_dir = templates_dir if templates_dir is not None else raw.get("templates_dir", "templates")
    if not isinstance(configured_templates_dir, (str, Path)) or not str(configured_templates_dir).strip():
        raise ConfigError(f"Template preset config {source} must define a valid 'templates_dir'.")

    base_dir = _resolve_templates_dir(configured_templates_dir, config_dir)

    presets = raw.get("presets")
    if not isinstance(presets, Mapping) or not presets:
        raise ConfigError(f"Template preset config {source} must define a non-empty 'presets' mapping.")

    validated: dict[str, TemplatePreset] = {}
    for key, value in presets.items():
        if not isinstance(key, str) or not key.strip():
            raise ConfigError(f"Template preset config {source} contains an invalid preset key.")
        preset_key = key.strip().lower()
        if not isinstance(value, Mapping):
            raise ConfigError(f"Template preset '{preset_key}' in {source} must be a mapping.")

        display_name = _required_string(value, "display_name", source, preset_key)
        template_file = _required_string(value, "template_file", source, preset_key)
        template_path = base_dir / template_file
        open_mode = str(value.get("open_mode", "create_from_template")).strip()
        if open_mode not in {"create_from_template", "open_session"}:
            raise ConfigError(
                f"Template preset '{preset_key}' in {source} has invalid open_mode '{open_mode}'."
            )

        track_build_specs = _validate_track_build_specs(value.get("track_build_specs"), source, preset_key)
        preset = TemplatePreset(
            key=preset_key,
            display_name=display_name,
            template_path=template_path,
            template_file=template_file,
            template_group=_optional_string(value.get("template_group")),
            template_name=_optional_string(value.get("template_name")),
            open_mode=open_mode,
            track_build_specs=track_build_specs,
        )
        if require_files and not preset.template_exists:
            raise ConfigError(f"Template file not found for preset '{preset_key}': {preset.template_path}")
        validated[preset_key] = preset

    return validated


def _resolve_templates_dir(templates_dir: str | Path, config_dir: Path) -> Path:
    path = Path(templates_dir).expanduser()
    if path.is_absolute():
        return path
    config_relative = (config_dir / path).resolve()
    if config_relative.exists():
        return config_relative
    runtime_relative = (_runtime_root() / path).resolve()
    if runtime_relative.exists():
        return runtime_relative
    return config_relative


def _runtime_root() -> Path:
    """Return the app/runtime root used for bundled relative resources."""
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve()
        for candidate in (executable.parent, *executable.parents):
            if (candidate / "templates").exists() or (candidate / "presets").exists():
                return candidate
    return Path.cwd()


def _required_string(value: Mapping[str, Any], field: str, source: str, preset_key: str) -> str:
    raw = value.get(field)
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"Template preset '{preset_key}' in {source} must define '{field}'.")
    return raw.strip()


def _optional_string(raw: Any) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    return value or None


def _validate_track_build_specs(raw: Any, source: str, preset_key: str) -> TrackBuildSpecs:
    if not isinstance(raw, Mapping) or not raw:
        raise ConfigError(f"Template preset '{preset_key}' in {source} must define track_build_specs.")

    main_output = _optional_string(raw.get("main_output")) or "Main Out"
    folders = _validate_folders(raw.get("folders"), source, preset_key)
    targets = _validate_targets(raw.get("targets"), folders, source, preset_key)

    return TrackBuildSpecs(folders=folders, targets=targets, main_output=main_output)


def _validate_folders(raw: Any, source: str, preset_key: str) -> tuple[FolderBuildSpec, ...]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError(f"Template preset '{preset_key}' in {source} must define track_build_specs.folders.")

    folders: list[FolderBuildSpec] = []
    seen: set[str] = set()
    for value in raw:
        if not isinstance(value, Mapping):
            raise ConfigError(f"Folder spec for template preset '{preset_key}' in {source} must be a mapping.")
        name = _required_string(value, "name", source, preset_key)
        if name in seen:
            raise ConfigError(f"Template preset '{preset_key}' in {source} repeats folder '{name}'.")
        seen.add(name)
        folders.append(
            FolderBuildSpec(
                name=name,
                format=_required_string(value, "format", source, preset_key),
                output=_optional_string(value.get("output")),
            )
        )
    folder_names = {folder.name for folder in folders}
    for folder in folders:
        if folder.output and folder.output not in folder_names:
            raise ConfigError(
                f"Folder '{folder.name}' for template preset '{preset_key}' in {source} "
                f"routes to unknown folder '{folder.output}'."
            )
    return tuple(folders)


def _validate_targets(
    raw: Any,
    folders: Sequence[FolderBuildSpec],
    source: str,
    preset_key: str,
) -> dict[str, TrackTargetSpec]:
    if not isinstance(raw, Mapping) or not raw:
        raise ConfigError(f"Template preset '{preset_key}' in {source} must define track_build_specs.targets.")

    targets: dict[str, TrackTargetSpec] = {}
    for role, value in raw.items():
        if not isinstance(role, str) or not role.strip():
            raise ConfigError(f"Template preset '{preset_key}' in {source} contains an invalid route role.")
        if not isinstance(value, Mapping):
            raise ConfigError(
                f"Routing target '{role}' for template preset '{preset_key}' in {source} must be a mapping."
            )
        role_key = role.strip().lower()
        folder = _required_string(value, "folder", source, preset_key)
        targets[role_key] = TrackTargetSpec(
            role=role_key,
            folder=folder,
            format=_required_string(value, "format", source, preset_key),
            reference_track=_optional_string(value.get("reference_track")),
            signalpath_id=_optional_string(value.get("signalpath_id")),
        )
    return targets
