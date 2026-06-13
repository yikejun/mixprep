"""Audio import and spotting helpers for prepared Pro Tools tracks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from mixprep.build_tracks import ImportTrack
from mixprep.classify_files import AUDIO_EXTENSIONS
from mixprep.pt_sdk import PtClient, PtError


class ImportAudioError(PtError):
    """Raised when MixPrep cannot import audio through PTSL."""


@dataclass(frozen=True)
class ImportedAudio:
    """One imported source file and its destination track."""

    source_path: Path
    track_id: str
    track_name: str
    clip_ids: tuple[str, ...] = ()

    @property
    def clip_id(self) -> str | None:
        """Backward-compatible first clip id for mono imports and older reports."""
        return self.clip_ids[0] if self.clip_ids else None


@dataclass(frozen=True)
class ImportAudioResult:
    """Result of importing audio to the clip list and spotting it."""

    imported: tuple[ImportedAudio, ...]
    clip_list_response: Mapping[str, Any]
    spotted_count: int


def import_audio_to_tracks(
    client: PtClient,
    import_tracks: Sequence[ImportTrack],
    *,
    audio_media_mode: str = "copy",
) -> ImportAudioResult:
    """Import WAV/AIFF/MP3 files to the clip list, then spot clips to tracks."""
    if not import_tracks:
        return ImportAudioResult(imported=(), clip_list_response={}, spotted_count=0)
    media_mode = audio_media_mode.lower().strip()
    if media_mode not in {"copy", "add"}:
        raise ImportAudioError("audio_media_mode must be 'copy' or 'add'.")
    audio_operation = "AOperations_CopyAudio" if media_mode == "copy" else "AOperations_AddAudio"

    source_paths = tuple(_absolute_source_path(track.source_path) for track in import_tracks)
    unsupported = [path for path in source_paths if path.suffix.lower() not in AUDIO_EXTENSIONS]
    if unsupported:
        raise ImportAudioError(f"Unsupported audio file type: {unsupported[0]}")

    before_clips = _clip_records_by_id(_get_clip_list(client))
    file_list = [str(path) for path in source_paths]
    clip_response = client.call(
        "CId_ImportAudioToClipList",
        {
            "file_list": file_list,
            "audio_operations": audio_operation,
            "destination_path": "",
        },
    )
    if not isinstance(clip_response, Mapping):
        raise ImportAudioError("CId_ImportAudioToClipList returned an invalid response.")

    response_ids = _clip_ids_from_response(clip_response)
    after_clips = _clip_records_by_id(_get_clip_list(client))
    clip_id_groups = _resolve_imported_clip_id_groups(
        source_paths,
        before_clips=before_clips,
        after_clips=after_clips,
        response_ids=response_ids,
    )
    imported = tuple(
        ImportedAudio(
            source_path=track.source_path,
            track_id=track.id,
            track_name=track.name,
            clip_ids=clip_id_groups[index] if index < len(clip_id_groups) else (),
        )
        for index, track in enumerate(import_tracks)
    )
    spotted_count = _spot_imported_clips(client, imported)
    return ImportAudioResult(imported=imported, clip_list_response=clip_response, spotted_count=spotted_count)


def _clip_ids_from_response(response: Mapping[str, Any]) -> list[str]:
    for key in ("clip_ids", "created_clip_ids", "imported_clip_ids"):
        value = response.get(key)
        if isinstance(value, list):
            return [str(item) for item in value if str(item)]
    clips = response.get("clips")
    if isinstance(clips, list):
        return [str(clip.get("id")) for clip in clips if isinstance(clip, Mapping) and clip.get("id")]
    return []


def _get_clip_list(client: PtClient) -> Mapping[str, Any]:
    response = client.call("CId_GetClipList", {})
    return response if isinstance(response, Mapping) else {}


def _clip_records_by_id(response: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    clips = response.get("clip_list", response.get("clips", []))
    if not isinstance(clips, list):
        return {}
    records: dict[str, Mapping[str, Any]] = {}
    for clip in clips:
        if not isinstance(clip, Mapping):
            continue
        clip_id = _string(clip.get("id")) or _string(clip.get("clip_id"))
        if clip_id:
            records[clip_id] = clip
    return records


def _resolve_imported_clip_id_groups(
    source_paths: Sequence[Path],
    *,
    before_clips: Mapping[str, Mapping[str, Any]],
    after_clips: Mapping[str, Mapping[str, Any]],
    response_ids: Sequence[str],
) -> list[tuple[str, ...]]:
    resolved: list[tuple[str, ...]] = []
    used: set[str] = set()
    new_records = [
        (clip_id, clip)
        for clip_id, clip in after_clips.items()
        if clip_id not in before_clips
    ]
    response_index = 0
    for source_path in source_paths:
        matches = _match_clips_for_source(source_path, new_records, used)
        if matches:
            resolved.append(matches)
            used.update(matches)
            continue
        fallback_group = _next_unused_clip_group(new_records, used)
        if fallback_group:
            resolved.append(fallback_group)
            used.update(fallback_group)
            continue
        fallback: str | None = None
        while response_index < len(response_ids):
            candidate = response_ids[response_index]
            response_index += 1
            if candidate and candidate not in used:
                fallback = candidate
                break
        if fallback:
            resolved.append((fallback,))
            used.add(fallback)
        else:
            resolved.append(())
    return resolved


def _match_clips_for_source(
    source_path: Path,
    records: Sequence[tuple[str, Mapping[str, Any]]],
    used: set[str],
) -> tuple[str, ...]:
    source_stem = _normalize_clip_name(source_path.stem)
    source_name = _normalize_clip_name(source_path.name)
    exact_matches: list[tuple[str, Mapping[str, Any]]] = []
    matches: list[tuple[str, Mapping[str, Any]]] = []
    for clip_id, clip in records:
        if clip_id in used:
            continue
        clip_names = _normalized_clip_names(clip)
        if source_stem and source_stem in clip_names:
            exact_matches.append((clip_id, clip))
            continue
        if source_name and source_name in clip_names:
            exact_matches.append((clip_id, clip))
            continue
        clip_text = _normalize_clip_name(
            " ".join(
                _string(clip.get(key))
                for key in (
                    "name",
                    "clip_name",
                    "clip_full_name",
                    "clip_root_name",
                    "file_name",
                    "filename",
                    "source_file_name",
                    "source_path",
                )
            )
        )
        if source_stem and source_stem in clip_text:
            matches.append((clip_id, clip))
            continue
        if source_name and source_name in clip_text:
            matches.append((clip_id, clip))
    if exact_matches:
        return tuple(clip_id for clip_id, _clip in sorted(exact_matches, key=_clip_sort_key))
    return tuple(clip_id for clip_id, _clip in sorted(matches, key=_clip_sort_key))


def _normalized_clip_names(clip: Mapping[str, Any]) -> set[str]:
    names: set[str] = set()
    for key in (
        "name",
        "clip_name",
        "clip_full_name",
        "clip_root_name",
        "file_name",
        "filename",
        "source_file_name",
        "source_path",
    ):
        value = _string(clip.get(key))
        if not value:
            continue
        names.add(_normalize_clip_name(value))
        names.add(_normalize_clip_name(Path(value).stem))
        names.add(_normalize_clip_name(_strip_clip_channel_suffix(value)))
    return {name for name in names if name}


def _strip_clip_channel_suffix(value: str) -> str:
    return re.sub(r"\.(?:l|r|c|ls|rs|lfe)$", "", value, flags=re.IGNORECASE)


def _next_unused_clip_group(
    records: Sequence[tuple[str, Mapping[str, Any]]],
    used: set[str],
) -> tuple[str, ...]:
    remaining = [(clip_id, clip) for clip_id, clip in records if clip_id not in used]
    if not remaining:
        return ()
    first_id, first_clip = remaining[0]
    file_id = _string(first_clip.get("file_id"))
    if file_id:
        matches = [(clip_id, clip) for clip_id, clip in remaining if _string(clip.get("file_id")) == file_id]
        return tuple(clip_id for clip_id, _clip in sorted(matches, key=_clip_sort_key))

    root = _clip_group_root(first_clip)
    if root:
        matches = [(clip_id, clip) for clip_id, clip in remaining if _clip_group_root(clip) == root]
        return tuple(clip_id for clip_id, _clip in sorted(matches, key=_clip_sort_key))
    return (first_id,)


def _clip_group_root(clip: Mapping[str, Any]) -> str:
    name = _string(clip.get("clip_root_name")) or _string(clip.get("clip_full_name")) or _string(clip.get("name"))
    return _strip_clip_channel_suffix(name).lower()


def _clip_sort_key(item: tuple[str, Mapping[str, Any]]) -> tuple[str, str]:
    clip_id, clip = item
    name = (
        _string(clip.get("clip_full_name"))
        or _string(clip.get("clip_root_name"))
        or _string(clip.get("name"))
        or _string(clip.get("clip_name"))
        or clip_id
    ).lower()
    return (name, clip_id)


def _normalize_clip_name(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def _absolute_source_path(path: Path) -> Path:
    expanded = Path(path).expanduser()
    return expanded if expanded.is_absolute() else expanded.resolve()


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _spot_imported_clips(client: PtClient, imported: Sequence[ImportedAudio]) -> int:
    count = 0
    for item in imported:
        if not item.clip_ids:
            continue
        try:
            client.call(
                "CId_SpotClipsByID",
                {
                    "src_clips": list(item.clip_ids),
                    "dst_track_id": item.track_id,
                    "dst_location_data": {
                        "location_type": "SLType_Start",
                        "location": {
                            "location": "0",
                            "time_type": "TLType_Samples",
                        },
                    },
                },
            )
        except PtError as exc:
            raise ImportAudioError(
                f"Could not spot clip from '{item.source_path}' to track '{item.track_name}' ({item.track_id}): {exc}"
            ) from exc
        count += 1
    return count
