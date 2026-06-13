"""Structured MixPrep preset loading and validation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from mixprep.config import ConfigError


@dataclass(frozen=True)
class TrackTemplate:
    """A semantic group of prepared tracks inside a preset."""

    role: str
    destination_track: str | None
    expected_format: str | None
    tracks: tuple[str, ...]


@dataclass(frozen=True)
class SignalPathRoute:
    """Measured `output_signalpath_id` membership from PTSL captures."""

    signalpath_id: str
    label: str
    destination_track: str | None
    tracks: tuple[str, ...]
    note: str | None = None


@dataclass(frozen=True)
class MixPrepPreset:
    """Validated YAML preset definition."""

    key: str
    name: str
    template_path: Path | None
    track_templates: dict[str, TrackTemplate]
    signal_paths: dict[str, SignalPathRoute]
    classification_rules: tuple[Mapping[str, Any], ...]
    track_colors: dict[str, str]

    @property
    def has_template(self) -> bool:
        """Return whether this preset is backed by a `.ptx` file."""
        return self.template_path is not None

    @property
    def template_exists(self) -> bool:
        """Return whether the configured `.ptx` file exists."""
        return self.template_path is not None and self.template_path.exists()


def load_mixprep_preset(
    path: str | Path,
    *,
    require_template: bool = False,
) -> MixPrepPreset:
    """Load and validate a structured MixPrep preset YAML file."""
    preset_path = Path(path)
    try:
        raw = yaml.safe_load(preset_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Preset file not found: {preset_path}") from exc
    except OSError as exc:
        raise ConfigError(f"Could not read preset file {preset_path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in preset file {preset_path}: {exc}") from exc

    return validate_mixprep_preset(
        raw,
        source=str(preset_path),
        base_dir=preset_path.parent.parent.resolve(),
        require_template=require_template,
    )


def validate_mixprep_preset(
    raw: Any,
    *,
    source: str = "<memory>",
    base_dir: str | Path = Path("."),
    require_template: bool = False,
) -> MixPrepPreset:
    """Validate raw structured preset data loaded from YAML."""
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Preset {source} must be a YAML mapping.")

    key = _required_string(raw, "key", source).lower()
    name = _required_string(raw, "name", source)
    template_path = _validate_template(raw.get("template"), source, Path(base_dir), require_template)
    track_templates = _validate_track_templates(raw.get("track_templates", {}), source)
    known_routing = raw.get("known_routing", {})
    if not isinstance(known_routing, Mapping):
        raise ConfigError(f"Preset {source} known_routing must be a mapping.")
    signal_paths = _validate_signal_paths(known_routing.get("signal_paths", {}), source)
    classification_rules = _validate_classification_rules(raw.get("classification_rules", ()), source)
    track_colors = _validate_track_colors(raw.get("track_colors", {}), source)

    if not track_templates and not classification_rules:
        raise ConfigError(f"Preset {source} must define track_templates or classification_rules.")

    return MixPrepPreset(
        key=key,
        name=name,
        template_path=template_path,
        track_templates=track_templates,
        signal_paths=signal_paths,
        classification_rules=classification_rules,
        track_colors=track_colors,
    )


def _validate_template(raw: Any, source: str, base_dir: Path, require_template: bool) -> Path | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        template_file = raw
    elif isinstance(raw, Mapping):
        template_file = _required_string(raw, "path", source)
    else:
        raise ConfigError(f"Preset {source} has invalid template definition.")

    path = Path(template_file).expanduser()
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    if path.suffix.lower() != ".ptx":
        raise ConfigError(f"Preset {source} template must point to a .ptx file.")
    if require_template and not path.exists():
        raise ConfigError(f"Template file not found for preset {source}: {path}")
    return path


def _validate_track_templates(raw: Any, source: str) -> dict[str, TrackTemplate]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Preset {source} track_templates must be a mapping.")

    templates: dict[str, TrackTemplate] = {}
    for role, value in raw.items():
        role_key = _validate_key(role, source, "track template role")
        if not isinstance(value, Mapping):
            raise ConfigError(f"Track template '{role_key}' in {source} must be a mapping.")
        templates[role_key] = TrackTemplate(
            role=role_key,
            destination_track=_optional_string(value.get("destination_track")),
            expected_format=_optional_string(value.get("expected_format")),
            tracks=_required_string_tuple(value.get("tracks"), source, f"track template '{role_key}' tracks"),
        )
    return templates


def _validate_signal_paths(raw: Any, source: str) -> dict[str, SignalPathRoute]:
    if raw is None:
        raise ConfigError(f"Preset {source} known_routing.signal_paths must be a mapping.")
    if not raw:
        return {}
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Preset {source} known_routing.signal_paths must be a mapping.")

    routes: dict[str, SignalPathRoute] = {}
    for signalpath_id, value in raw.items():
        path_id = _validate_signalpath_id(signalpath_id, source)
        if not isinstance(value, Mapping):
            raise ConfigError(f"Signal path '{path_id}' in {source} must be a mapping.")
        routes[path_id] = SignalPathRoute(
            signalpath_id=path_id,
            label=_required_string(value, "label", source),
            destination_track=_optional_string(value.get("destination_track")),
            tracks=_required_string_tuple(value.get("tracks"), source, f"signal path '{path_id}' tracks"),
            note=_optional_string(value.get("note")),
        )
    return routes


def _validate_classification_rules(raw: Any, source: str) -> tuple[Mapping[str, Any], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise ConfigError(f"Preset {source} classification_rules must be a list.")
    for index, rule in enumerate(raw, start=1):
        if not isinstance(rule, Mapping):
            raise ConfigError(f"Classification rule {index} in {source} must be a mapping.")
        if not isinstance(rule.get("role"), str) or not rule["role"].strip():
            raise ConfigError(f"Classification rule {index} in {source} must define role.")
    return tuple(raw)


def _validate_track_colors(raw: Any, source: str) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Preset {source} track_colors must be a mapping.")
    colors: dict[str, str] = {}
    for role, color in raw.items():
        role_key = _validate_key(role, source, "track color role")
        if not isinstance(color, str) or not color.strip():
            raise ConfigError(f"Preset {source} contains an invalid color for '{role_key}'.")
        colors[role_key] = color.strip()
    return colors


def _required_string(value: Mapping[str, Any], field: str, source: str) -> str:
    raw = value.get(field)
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"Preset {source} must define a non-empty string '{field}'.")
    return raw.strip()


def _optional_string(raw: Any) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    return value or None


def _required_string_tuple(raw: Any, source: str, field: str) -> tuple[str, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or not raw:
        raise ConfigError(f"Preset {source} must define a non-empty list for {field}.")
    values: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"Preset {source} contains an invalid item in {field}.")
        values.append(item.strip())
    return tuple(values)


def _validate_key(raw: Any, source: str, label: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"Preset {source} contains an invalid {label}.")
    return raw.strip().lower()


def _validate_signalpath_id(raw: Any, source: str) -> str:
    if not isinstance(raw, str):
        raise ConfigError(f"Preset {source} contains an invalid signalpath_id.")
    value = raw.strip()
    if value == "unassigned":
        return value
    if not value.startswith("0x"):
        raise ConfigError(f"Preset {source} signalpath_id '{value}' must be hex or 'unassigned'.")
    return value.lower()
