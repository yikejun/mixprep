from __future__ import annotations

from pathlib import Path
from typing import Any
import wave

import numpy as np
import pytest

from mixprep.config import ConfigError
from mixprep.import_audio import ImportedAudio
from mixprep.strip_silence import detect_non_silent_regions, strip_silence_on_imports, strip_silence_on_tracks
from mixprep.strip_silence_presets import load_strip_silence_preset


TEST_SAMPLE_RATE = 48_000


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, method: str, body: dict[str, Any] | None = None, **_: Any) -> Any:
        self.calls.append((method, body or {}))
        if method == "CId_GetClipList":
            return {"clip_list": [{"id": "before"}]}
        return {}


def test_detect_non_silent_regions_keeps_regions_over_minimum(tmp_path: Path) -> None:
    path = tmp_path / "tone.wav"
    _write_test_wave(path)

    regions = detect_non_silent_regions(path, threshold_db=-60, min_clip_ms=500)

    assert len(regions) == 1
    assert 0.94 <= regions[0].start_seconds <= 0.96
    assert 1.74 <= regions[0].end_seconds <= 1.76


def test_detect_non_silent_regions_keeps_short_hits_and_merges_short_gaps(tmp_path: Path) -> None:
    path = tmp_path / "short_hits.wav"
    _write_segments(
        path,
        [
            ("silence", 1000),
            ("tone", 100),
            ("silence", 200),
            ("tone", 100),
            ("silence", 1000),
        ],
    )

    regions = detect_non_silent_regions(path, threshold_db=-60, min_clip_ms=500)

    assert len(regions) == 1
    assert 0.94 <= regions[0].start_seconds <= 0.96
    assert 1.54 <= regions[0].end_seconds <= 1.56


def test_detect_non_silent_regions_keeps_peak_transients(tmp_path: Path) -> None:
    path = tmp_path / "peak_transient.wav"
    _write_peak_transient(path)

    regions = detect_non_silent_regions(path, threshold_db=-60, min_clip_ms=500)

    assert len(regions) == 1
    assert 0.94 <= regions[0].start_seconds <= 0.96
    assert 1.15 <= regions[0].end_seconds <= 1.16


def test_strip_silence_reports_before_after_and_applies_fades(tmp_path: Path) -> None:
    path = tmp_path / "tone.wav"
    _write_test_wave(path)
    client = FakeClient()
    imported = ImportedAudio(path, "t1", "MP_tone", "clip1")

    result = strip_silence_on_imports(client, [imported])

    assert result.before_count == 1
    assert result.after_count == 1
    assert ("CId_SetEditMode", {"edit_mode": "EMode_Slip"}) in client.calls
    assert ("CId_SelectTracksByName", {"track_names": ["MP_tone"], "selection_mode": "SMode_Replace"}) in client.calls
    first_selection_index = next(index for index, call in enumerate(client.calls) if call[0] == "CId_SetTimelineSelection")
    assert client.calls.index(("CId_SelectAllClipsOnTrack", {"track_id": "t1"})) < first_selection_index
    clear_calls = [call for call in client.calls if call[0] == "CId_Clear"]
    selection_calls = [call for call in client.calls if call[0] == "CId_SetTimelineSelection"]
    assert len(clear_calls) == 2
    assert len(selection_calls) == 2
    assert selection_calls[0][1]["location_type"] == "TLType_Seconds"
    assert ("CId_SelectAllClipsOnTrack", {"track_id": "t1"}) in client.calls
    assert any(call[0] == "CId_CreateFadesBasedOnPreset" for call in client.calls)


def test_load_strip_silence_preset_validates_named_values() -> None:
    preset = load_strip_silence_preset("guitars")

    assert preset.threshold_db == -55.0
    assert preset.fade_ms == 8.0
    assert preset.min_clip_ms == 300.0
    assert preset.fade_preset_name == "MixPrep 8ms"

    drums = load_strip_silence_preset("drums")

    assert drums.threshold_db == -58.0
    assert drums.fade_ms == 5.0
    assert drums.min_clip_ms == 500.0
    assert drums.fade_preset_name == "MixPrep 5ms"


def test_load_strip_silence_preset_rejects_unknown_name() -> None:
    with pytest.raises(ConfigError, match="Unknown strip-silence preset"):
        load_strip_silence_preset("aggressive")


def test_strip_silence_on_tracks_applies_fade_preset() -> None:
    client = FakeClient()

    result = strip_silence_on_tracks(
        client,
        ["Kick"],
        threshold_db=-48,
        fade_ms=5,
        min_clip_ms=200,
        fade_preset_name="MixPrep 5ms",
    )

    assert result.threshold_db == -48
    assert result.fade_ms == 5
    assert result.min_clip_ms == 200
    assert ("CId_SelectAllClipsOnTrack", {"track_name": "Kick"}) in client.calls
    assert (
        "CId_CreateFadesBasedOnPreset",
        {"fade_preset_name": "MixPrep 5ms", "auto_adjust_bounds": True},
    ) in client.calls


def _write_test_wave(path: Path) -> None:
    _write_segments(path, [("silence", 1000), ("tone", 600), ("silence", 1000)])


def _write_segments(path: Path, segments: list[tuple[str, int]]) -> None:
    chunks = []
    for kind, length_ms in segments:
        length = int(TEST_SAMPLE_RATE * (length_ms / 1000.0))
        if kind == "silence":
            chunks.append(np.zeros(length, dtype=np.int32))
        elif kind == "tone":
            chunks.append(np.full(length, 262_144, dtype=np.int32))
        else:
            raise ValueError(f"Unknown segment kind: {kind}")
    _write_samples(path, np.concatenate(chunks))


def _write_peak_transient(path: Path) -> None:
    data = np.concatenate(
        [
            np.zeros(TEST_SAMPLE_RATE, dtype=np.int32),
            np.array([16_384], dtype=np.int32),
            np.zeros(TEST_SAMPLE_RATE, dtype=np.int32),
        ]
    )
    _write_samples(path, data)


def _write_samples(path: Path, data: np.ndarray) -> None:
    data = data.astype(np.int32, copy=False)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(3)
        handle.setframerate(TEST_SAMPLE_RATE)
        handle.writeframes(_pcm24_bytes(data))


def _pcm24_bytes(data: np.ndarray) -> bytes:
    clipped = np.clip(data, -(1 << 23), (1 << 23) - 1).astype(np.int32, copy=False)
    raw = bytearray()
    for sample in clipped:
        raw.extend(int(sample).to_bytes(3, byteorder="little", signed=True))
    return bytes(raw)
