"""Strip-silence planning and PTSL fade application for imported audio."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import soundfile as sf

from mixprep.import_audio import ImportedAudio
from mixprep.pt_sdk import PtClient, PtError


DEFAULT_THRESHOLD_DB = -60.0
DEFAULT_FADE_MS = 10.0
DEFAULT_MIN_CLIP_MS = 500.0
DEFAULT_PRE_ROLL_MS = 50.0
DEFAULT_POST_ROLL_MS = 150.0


class StripSilenceError(PtError):
    """Raised when strip-silence analysis or PTSL cleanup fails."""


@dataclass(frozen=True)
class AudioRegion:
    """A non-silent region detected in a source file."""

    start_seconds: float
    end_seconds: float


@dataclass(frozen=True)
class StripSilenceTrackReport:
    """Before/after cleanup counts for one imported track."""

    track_id: str
    track_name: str
    source_path: Path
    before_count: int
    after_count: int
    regions: tuple[AudioRegion, ...]


@dataclass(frozen=True)
class StripSilenceResult:
    """Aggregate strip-silence report."""

    threshold_db: float
    fade_ms: float
    min_clip_ms: float
    reports: tuple[StripSilenceTrackReport, ...]

    @property
    def before_count(self) -> int:
        return sum(report.before_count for report in self.reports)

    @property
    def after_count(self) -> int:
        return sum(report.after_count for report in self.reports)


def strip_silence_on_imports(
    client: PtClient,
    imported: Sequence[ImportedAudio],
    *,
    threshold_db: float = DEFAULT_THRESHOLD_DB,
    fade_ms: float = DEFAULT_FADE_MS,
    min_clip_ms: float = DEFAULT_MIN_CLIP_MS,
    fade_preset_name: str = "MixPrep 10ms",
) -> StripSilenceResult:
    """Analyze source files, report retained regions, and apply fade preset."""
    reports: list[StripSilenceTrackReport] = []
    for item in imported:
        before = _imported_clip_count(item)
        duration = _audio_duration_seconds(item.source_path)
        regions = detect_non_silent_regions(
            item.source_path,
            threshold_db=threshold_db,
            min_clip_ms=min_clip_ms,
        )
        silent_regions = _silent_regions(duration, regions, min_silence_ms=min_clip_ms)
        if silent_regions:
            _clear_silent_timeline_regions(client, item.track_name, item.track_id, silent_regions)
        if regions:
            client.call("CId_SelectAllClipsOnTrack", {"track_id": item.track_id})
            client.call(
                "CId_CreateFadesBasedOnPreset",
                {"fade_preset_name": fade_preset_name, "auto_adjust_bounds": True},
            )
        reports.append(
            StripSilenceTrackReport(
                track_id=item.track_id,
                track_name=item.track_name,
                source_path=item.source_path,
                before_count=before,
                after_count=len(regions),
                regions=regions,
            )
        )
    return StripSilenceResult(
        threshold_db=threshold_db,
        fade_ms=fade_ms,
        min_clip_ms=min_clip_ms,
        reports=tuple(reports),
    )


def strip_silence_on_tracks(
    client: PtClient,
    track_names: Sequence[str],
    *,
    threshold_db: float = DEFAULT_THRESHOLD_DB,
    fade_ms: float = DEFAULT_FADE_MS,
    min_clip_ms: float = DEFAULT_MIN_CLIP_MS,
    fade_preset_name: str = "MixPrep 10ms",
) -> StripSilenceResult:
    """Apply fade-preset cleanup to active-session tracks without source-file analysis."""
    reports: list[StripSilenceTrackReport] = []
    for track_name in track_names:
        client.call("CId_SelectAllClipsOnTrack", {"track_name": track_name})
        client.call(
            "CId_CreateFadesBasedOnPreset",
            {"fade_preset_name": fade_preset_name, "auto_adjust_bounds": True},
        )
        reports.append(
            StripSilenceTrackReport(
                track_id="",
                track_name=track_name,
                source_path=Path(),
                before_count=1,
                after_count=1,
                regions=(),
            )
        )
    return StripSilenceResult(
        threshold_db=threshold_db,
        fade_ms=fade_ms,
        min_clip_ms=min_clip_ms,
        reports=tuple(reports),
    )


def detect_non_silent_regions(
    path: str | Path,
    *,
    threshold_db: float = DEFAULT_THRESHOLD_DB,
    min_clip_ms: float = DEFAULT_MIN_CLIP_MS,
    pre_roll_ms: float = DEFAULT_PRE_ROLL_MS,
    post_roll_ms: float = DEFAULT_POST_ROLL_MS,
) -> tuple[AudioRegion, ...]:
    """Detect non-silent ranges and merge gaps too short to safely clear."""
    audio_path = Path(path)
    try:
        data, sample_rate = sf.read(str(audio_path), always_2d=True)
    except Exception as exc:  # pragma: no cover - exact backend exceptions vary.
        raise StripSilenceError(f"Could not read audio for strip silence: {audio_path}") from exc

    if sample_rate <= 0 or data.size == 0:
        return ()

    threshold = 10 ** (threshold_db / 20.0)
    frame_size = max(1, int(sample_rate * 0.01))
    min_silence_frames = max(1, int(sample_rate * (min_clip_ms / 1000.0)))
    pre_roll_frames = max(0, int(sample_rate * (pre_roll_ms / 1000.0)))
    post_roll_frames = max(0, int(sample_rate * (post_roll_ms / 1000.0)))
    mono_abs = abs(data).max(axis=1)

    raw_ranges: list[tuple[int, int]] = []
    start: int | None = None
    for frame_start in range(0, len(mono_abs), frame_size):
        frame_end = min(len(mono_abs), frame_start + frame_size)
        frame = mono_abs[frame_start:frame_end]
        frame_peak = float(frame.max(initial=0.0))
        is_loud = frame_peak >= threshold
        if is_loud and start is None:
            start = frame_start
        elif not is_loud and start is not None:
            raw_ranges.append((start, frame_start))
            start = None
    if start is not None:
        raw_ranges.append((start, len(mono_abs)))
    if not raw_ranges:
        return ()

    protected_ranges = [
        (max(0, start - pre_roll_frames), min(len(mono_abs), end + post_roll_frames))
        for start, end in raw_ranges
    ]
    merged_ranges: list[tuple[int, int]] = []
    current_start, current_end = protected_ranges[0]
    for start, end in protected_ranges[1:]:
        if start - current_end <= min_silence_frames:
            current_end = max(current_end, end)
        else:
            merged_ranges.append((current_start, current_end))
            current_start, current_end = start, end
    merged_ranges.append((current_start, current_end))

    return tuple(
        AudioRegion(start_seconds=start / sample_rate, end_seconds=end / sample_rate)
        for start, end in merged_ranges
        if end > start
    )


def _audio_duration_seconds(path: str | Path) -> float:
    audio_path = Path(path)
    try:
        info = sf.info(str(audio_path))
    except Exception as exc:  # pragma: no cover - exact backend exceptions vary.
        raise StripSilenceError(f"Could not read audio duration for strip silence: {audio_path}") from exc
    if info.samplerate <= 0:
        return 0.0
    return float(info.frames) / float(info.samplerate)


def _silent_regions(
    duration_seconds: float,
    regions: Sequence[AudioRegion],
    *,
    min_silence_ms: float,
) -> tuple[AudioRegion, ...]:
    if duration_seconds <= 0:
        return ()
    min_silence_seconds = max(0.0, min_silence_ms / 1000.0)
    if not regions:
        return (AudioRegion(0.0, duration_seconds),) if duration_seconds >= min_silence_seconds else ()
    silent: list[AudioRegion] = []
    cursor = 0.0
    for region in sorted(regions, key=lambda item: item.start_seconds):
        start = max(0.0, min(duration_seconds, region.start_seconds))
        end = max(0.0, min(duration_seconds, region.end_seconds))
        if start > cursor:
            silent.append(AudioRegion(cursor, start))
        cursor = max(cursor, end)
    if cursor < duration_seconds:
        silent.append(AudioRegion(cursor, duration_seconds))
    return tuple(
        region
        for region in silent
        if region.end_seconds - region.start_seconds >= min_silence_seconds
    )


def _clear_silent_timeline_regions(
    client: PtClient,
    track_name: str,
    track_id: str,
    silent_regions: Sequence[AudioRegion],
) -> None:
    if not silent_regions:
        return
    _set_slip_mode(client)
    _focus_track_edit_selection(client, track_name=track_name, track_id=track_id)
    for region in sorted(silent_regions, key=lambda item: item.start_seconds, reverse=True):
        client.call(
            "CId_SetTimelineSelection",
            {
                "in_time": _seconds_text(region.start_seconds),
                "out_time": _seconds_text(region.end_seconds),
                "location_type": "TLType_Seconds",
            },
        )
        client.call("CId_Clear", {})


def _focus_track_edit_selection(client: PtClient, *, track_name: str, track_id: str) -> None:
    client.call("CId_SelectTracksByName", {"track_names": [track_name], "selection_mode": "SMode_Replace"})
    try:
        client.call("CId_SelectAllClipsOnTrack", {"track_id": track_id})
    except PtError:
        client.call("CId_SelectAllClipsOnTrack", {"track_name": track_name})


def _set_slip_mode(client: PtClient) -> None:
    try:
        client.call("CId_SetEditMode", {"edit_mode": "EMode_Slip"})
    except PtError:
        return


def _seconds_text(value: float) -> str:
    return f"{max(0.0, value):.9f}".rstrip("0").rstrip(".") or "0"


def _imported_clip_count(item: ImportedAudio) -> int:
    clip_ids = item.clip_ids
    if isinstance(clip_ids, str):
        return 1 if clip_ids else 0
    return max(1, len(clip_ids))
