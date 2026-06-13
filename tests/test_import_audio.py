from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from mixprep.build_tracks import ImportTrack
from mixprep.import_audio import ImportAudioError, import_audio_to_tracks


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, method: str, body: dict[str, Any] | None = None, **_: Any) -> Any:
        self.calls.append((method, body or {}))
        if method == "CId_ImportAudioToClipList":
            return {"clip_ids": ["clip1"]}
        if method == "CId_GetClipList":
            return {}
        return {}


def test_import_audio_to_tracks_imports_clip_list_and_spots_clip() -> None:
    client = FakeClient()
    track = ImportTrack("t1", "MP_drums_Kick", Path("Kick.wav"), "drums", "drums", "sp1")

    result = import_audio_to_tracks(client, [track])

    assert result.imported[0].clip_id == "clip1"
    assert result.spotted_count == 1
    assert client.calls[0] == ("CId_GetClipList", {})
    assert client.calls[1] == (
        "CId_ImportAudioToClipList",
        {"file_list": [str(Path("Kick.wav").resolve())], "audio_operations": "AOperations_CopyAudio", "destination_path": ""},
    )
    assert client.calls[2] == ("CId_GetClipList", {})
    assert client.calls[3][0] == "CId_SpotClipsByID"
    assert client.calls[3][1]["dst_track_id"] == "t1"


def test_import_audio_resolves_clip_id_from_clip_list_when_import_response_omits_it() -> None:
    class ClipListClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetClipList" and len([call for call in self.calls if call[0] == method]) == 1:
                return {"clip_list": [{"id": "old", "name": "Old"}]}
            if method == "CId_GetClipList":
                return {"clip_list": [{"id": "old", "name": "Old"}, {"id": "new", "name": "Kick_01"}]}
            if method == "CId_ImportAudioToClipList":
                return {"file_list": [str(Path("Kick_01.wav").resolve())]}
            return {}

    client = ClipListClient()
    track = ImportTrack("t1", "Kick", Path("Kick_01.wav"), "drums", "drums", "sp1")

    result = import_audio_to_tracks(client, [track])

    assert result.imported[0].clip_id == "new"
    assert result.spotted_count == 1
    assert client.calls[-1][0] == "CId_SpotClipsByID"
    assert client.calls[-1][1]["src_clips"] == ["new"]


def test_import_audio_spots_split_stereo_clip_ids_together() -> None:
    class SplitStereoClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetClipList" and len([call for call in self.calls if call[0] == method]) == 1:
                return {"clip_list": []}
            if method == "CId_GetClipList":
                return {
                    "clip_list": [
                        {"clip_id": "left", "clip_full_name": "Pad_01.1.L", "clip_root_name": "Pad_01.1"},
                        {"clip_id": "right", "clip_full_name": "Pad_01.1.R", "clip_root_name": "Pad_01.1"},
                    ]
                }
            if method == "CId_ImportAudioToClipList":
                return {"clip_ids": ["left", "right"]}
            return {}

    client = SplitStereoClient()
    track = ImportTrack("t1", "Pad01", Path("Pad_01.wav"), "synth_pad", "Pad", "sp1")

    result = import_audio_to_tracks(client, [track])

    assert result.imported[0].clip_ids == ("left", "right")
    assert result.imported[0].clip_id == "left"
    assert client.calls[-1] == (
        "CId_SpotClipsByID",
        {
            "src_clips": ["left", "right"],
            "dst_track_id": "t1",
            "dst_location_data": {
                "location_type": "SLType_Start",
                "location": {
                    "location": "0",
                    "time_type": "TLType_Samples",
                },
            },
        },
    )


def test_import_audio_prefers_exact_clip_root_over_prefix_match() -> None:
    class DuplicateStemClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetClipList" and len([call for call in self.calls if call[0] == method]) == 1:
                return {"clip_list": []}
            if method == "CId_GetClipList":
                return {
                    "clip_list": [
                        {"clip_id": "one-l", "clip_full_name": "other_1_01.L", "clip_root_name": "other_1_01"},
                        {"clip_id": "one-r", "clip_full_name": "other_1_01.R", "clip_root_name": "other_1_01"},
                        {"clip_id": "two-l", "clip_full_name": "other_1_01_2.L", "clip_root_name": "other_1_01_2"},
                        {"clip_id": "two-r", "clip_full_name": "other_1_01_2.R", "clip_root_name": "other_1_01_2"},
                    ]
                }
            if method == "CId_ImportAudioToClipList":
                return {}
            return {}

    client = DuplicateStemClient()
    tracks = [
        ImportTrack("t1", "other101", Path("other_1_01.wav"), "other", "Other", "sp1"),
        ImportTrack("t2", "other1012", Path("other_1_01_2.wav"), "other", "Other", "sp1"),
    ]

    result = import_audio_to_tracks(client, tracks)

    assert result.imported[0].clip_ids == ("one-l", "one-r")
    assert result.imported[1].clip_ids == ("two-l", "two-r")
    spot_calls = [body for method, body in client.calls if method == "CId_SpotClipsByID"]
    assert [call["src_clips"] for call in spot_calls] == [["one-l", "one-r"], ["two-l", "two-r"]]


def test_import_audio_rejects_unsupported_suffix() -> None:
    client = FakeClient()
    track = ImportTrack("t1", "MP_bad", Path("notes.txt"), "other", "instruments", "sp1")

    with pytest.raises(ImportAudioError, match="Unsupported audio"):
        import_audio_to_tracks(client, [track])
