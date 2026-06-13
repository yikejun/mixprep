"""Merge numbered audio fragments into one test file per logical stem."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
from typing import Iterable, Sequence

from mixprep.classify_files import AUDIO_EXTENSIONS


NUMBERED_STEM_RE = re.compile(r"(?P<prefix>.+?)(?P<number>[_-]\d+)(?P<suffix>(?:[-_.]?[A-Za-z])?)$")
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._+\-\u4e00-\u9fff]+")


@dataclass(frozen=True)
class NumberedAudioMergeItem:
    group_name: str
    output_path: Path
    source_paths: tuple[Path, ...]


@dataclass(frozen=True)
class NumberedAudioMergeResult:
    output_dir: Path
    items: tuple[NumberedAudioMergeItem, ...]
    skipped_count: int


def merge_numbered_audio_fragments(source_dir: Path, output_dir: Path) -> NumberedAudioMergeResult:
    """Write a compact test set by concatenating same-stem numbered fragments."""
    source_dir = source_dir.expanduser()
    output_dir = output_dir.expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)

    groups = _group_audio_files(_iter_audio_files(source_dir))
    items: list[NumberedAudioMergeItem] = []
    skipped = 0
    for group_name, paths in sorted(groups.items()):
        output_path = output_dir / f"{_safe_group_name(group_name)}.wav"
        try:
            if len(paths) == 1:
                shutil.copy2(paths[0], output_path)
            else:
                _concatenate_waves(paths, output_path)
        except Exception:
            skipped += len(paths)
            continue
        items.append(NumberedAudioMergeItem(group_name=group_name, output_path=output_path, source_paths=tuple(paths)))
    return NumberedAudioMergeResult(output_dir=output_dir, items=tuple(items), skipped_count=skipped)


def _iter_audio_files(source_dir: Path) -> Iterable[Path]:
    for path in sorted(source_dir.iterdir(), key=lambda item: item.name.casefold()):
        if not path.is_file() or path.name.startswith("._"):
            continue
        if path.suffix.lower() in AUDIO_EXTENSIONS:
            yield path


def _group_audio_files(paths: Iterable[Path]) -> dict[str, list[Path]]:
    groups: dict[str, list[Path]] = {}
    for path in paths:
        key = _group_key(path)
        groups.setdefault(key, []).append(path)
    for key, values in groups.items():
        values.sort(key=_sort_key)
    return groups


def _group_key(path: Path) -> str:
    stem = path.stem
    match = NUMBERED_STEM_RE.match(stem)
    if match:
        suffix = match.group("suffix") or ""
        return _join_prefix_suffix(match.group("prefix"), suffix)
    return stem


def _sort_key(path: Path) -> tuple[str, int, str]:
    match = NUMBERED_STEM_RE.match(path.stem)
    number = int(match.group("number").lstrip("_-")) if match else -1
    return (_group_key(path).casefold(), number, path.name.casefold())


def _safe_group_name(value: str) -> str:
    clean = SAFE_NAME_RE.sub("_", value).strip("._- ")
    clean = re.sub(r"\.{2,}", ".", clean)
    clean = re.sub(r"_{2,}", "_", clean)
    clean = re.sub(r"-{2,}", "-", clean)
    return clean or "merged"


def _join_prefix_suffix(prefix: str, suffix: str) -> str:
    if not suffix:
        return prefix.rstrip("._- ")
    clean_prefix = prefix.rstrip("._- ")
    clean_suffix = suffix.lstrip("._- ")
    separator = "." if suffix.startswith(".") else suffix[:1]
    if separator not in {".", "-", "_"}:
        separator = ""
    return f"{clean_prefix}{separator}{clean_suffix}".strip("._- ")


def _concatenate_waves(paths: Sequence[Path], output_path: Path) -> None:
    import soundfile as sf

    first = sf.info(str(paths[0]))
    with sf.SoundFile(
        str(output_path),
        mode="w",
        samplerate=first.samplerate,
        channels=first.channels,
        format="WAV",
        subtype=first.subtype,
    ) as out:
        for path in paths:
            info = sf.info(str(path))
            if info.samplerate != first.samplerate or info.channels != first.channels:
                raise ValueError(f"Audio format mismatch in numbered group: {path}")
            with sf.SoundFile(str(path), mode="r") as src:
                while True:
                    block = src.read(frames=262_144, dtype="float32", always_2d=True)
                    if len(block) == 0:
                        break
                    out.write(block)
