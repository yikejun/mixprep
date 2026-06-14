from __future__ import annotations

from pathlib import Path
import wave

from mixprep.audio_classify import AudioContentResult, AudioPrediction
from mixprep.classify_files import (
    classify_audio_file,
    classify_audio_files,
    cross_validate_content_with_filename,
    organize_classified_files,
    rename_classified_files,
    resolve_preset_target_role,
)
from mixprep.presets import TrackTemplate


class FakeContentClassifier:
    def __init__(self, result: AudioContentResult, *, confidence_threshold: float = 0.35) -> None:
        self.result = result
        self.confidence_threshold = confidence_threshold
        self.paths: list[Path] = []

    def classify_file(self, path: Path) -> AudioContentResult:
        self.paths.append(path)
        return AudioContentResult(
            path=path,
            detected_instrument=self.result.detected_instrument,
            confidence=self.result.confidence,
            suggested_filename=self.result.suggested_filename,
            top_predictions=self.result.top_predictions,
            source=self.result.source,
        )


def test_classify_audio_files_scans_supported_files_and_reads_wave_metadata(tmp_path: Path) -> None:
    _write_wave(tmp_path / "Kick_In.wav", channels=1, framerate=48000, frames=4800)
    _write_wave(tmp_path / "nested" / "Room_ST.wav", channels=2, framerate=48000, frames=24000)
    (tmp_path / "._Kick_In.wav").write_bytes(b"not audio")
    (tmp_path / "notes.txt").write_text("ignore", encoding="utf-8")

    results = classify_audio_files(
        tmp_path,
        [
            {"role": "drums", "match": {"names": ["kick", "room"]}},
        ],
    )

    assert [item.path.name for item in results] == ["Kick_In.wav", "Room_ST.wav"]
    assert [item.channel_count for item in results] == [1, 2]
    assert results[0].channel_format == "mono"
    assert results[1].channel_format == "stereo"
    assert results[0].duration_seconds == 0.1
    assert results[1].detected_role == "drums"


def test_classify_audio_file_uses_manual_override_before_rules(tmp_path: Path) -> None:
    path = tmp_path / "ambiguous.wav"
    _write_wave(path, channels=1)

    result = classify_audio_file(
        path,
        [{"role": "drums", "match": {"names": ["ambiguous"]}}],
        manual_overrides={"ambiguous.wav": "Lead Vocal"},
    )

    assert result.detected_role == "lead_vocal"
    assert result.confidence == "manual"
    assert result.target_track == "Lead Vocal"


def test_classify_audio_file_resolves_target_track_from_track_template(tmp_path: Path) -> None:
    path = tmp_path / "LV_Verse.wav"
    _write_wave(path, channels=1)

    result = classify_audio_file(
        path,
        [{"role": "vocals", "match": {"names": ["lv", "verse"]}}],
        track_templates={
            "vocals": TrackTemplate(
                role="vocals",
                destination_track="VOC",
                expected_format="TFormat_Stereo",
                tracks=("LV", "LV_Verse"),
            )
        },
    )

    assert result.detected_role == "vocals"
    assert result.target_track == "VOC"
    assert result.confidence == "exact"


def test_classify_audio_file_returns_unknown_for_unmatched_files(tmp_path: Path) -> None:
    path = tmp_path / "mystery.wav"
    _write_wave(path, channels=2)

    result = classify_audio_file(path, [{"role": "drums", "match": {"names": ["kick"]}}])

    assert result.detected_role == "unknown"
    assert result.target_track == "Other"
    assert result.confidence == "fallback"


def test_classify_audio_file_treats_bare_solo_as_instrumental_solo(tmp_path: Path) -> None:
    path = tmp_path / "Solo_02 L.wav"
    _write_wave(path, channels=1)

    result = classify_audio_file(path)

    assert result.detected_role == "solo"
    assert result.target_track == "Solo"


def test_classify_audio_file_keeps_explicit_solo_vocal_as_lead_vocal(tmp_path: Path) -> None:
    path = tmp_path / "Solo Vocal.wav"
    _write_wave(path, channels=1)

    result = classify_audio_file(path)

    assert result.detected_role == "lead_vocal"
    assert result.target_track == "Lead Vocal"


def test_classify_audio_file_recognizes_classical_pair_and_harpsichord_names(tmp_path: Path) -> None:
    ab = tmp_path / "AB_02 R.wav"
    harpsichord = tmp_path / "Harpsichord_02 L.wav"
    _write_wave(ab, channels=1)
    _write_wave(harpsichord, channels=1)

    assert classify_audio_file(ab).detected_role == "main_pair"
    assert classify_audio_file(harpsichord).detected_role == "harpsichord"


def test_content_classifier_overrides_filename_rules_and_maps_pop_target(tmp_path: Path) -> None:
    path = tmp_path / "LV_Verse.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="drums",
            confidence=0.92,
            suggested_filename="drums_LV_Verse.wav",
            top_predictions=(),
            source="panns",
        )
    )

    result = classify_audio_file(
        path,
        [{"role": "vocals", "match": {"names": ["lv", "verse"]}}],
        track_templates={
            "drums": {"destination_track": "Drum", "tracks": ["Kick"]},
            "vocals": {"destination_track": "VOC", "tracks": ["LV"]},
            "instruments": {"destination_track": "INS", "tracks": ["Bass"]},
        },
        audio_content_classifier=classifier,
    )

    assert result.detected_role == "drums"
    assert result.target_track == "Drum"
    assert result.confidence == "0.92"
    assert result.classifier_source == "cross_validated"


def test_high_confidence_content_ignores_filename_contradiction(tmp_path: Path) -> None:
    path = tmp_path / "FX1_01.wav"
    _write_wave(path, channels=2)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="backing_vocal",
            confidence=0.8,
            suggested_filename="backing_vocal_FX1_01.wav",
            top_predictions=(),
            source="panns",
        )
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)

    assert result.detected_role == "backing_vocal"
    assert result.classifier_source == "cross_validated"


def test_structural_filename_role_overrides_high_confidence_content(tmp_path: Path) -> None:
    cases = [
        ("AB_02 L.wav", "strings", "main_pair"),
        ("StLR _03.wav", "other", "main_pair"),
        ("Solo_02 L.wav", "strings", "solo"),
        ("Harpsichord_02 L.wav", "piano", "harpsichord"),
    ]

    for filename, content_role, expected_role in cases:
        path = tmp_path / filename
        _write_wave(path, channels=1)
        classifier = FakeContentClassifier(
            AudioContentResult(
                path=path,
                detected_instrument=content_role,
                confidence=0.92,
                suggested_filename=f"{content_role}_{path.name}",
                top_predictions=(),
                source="panns",
            )
        )

        result = classify_audio_file(path, audio_content_classifier=classifier)

        assert result.detected_role == expected_role
        assert result.classifier_source == "cross_validated"


def test_vocal_filename_subtype_overrides_vocal_content_subtype(tmp_path: Path) -> None:
    path = tmp_path / "BV nv.dup1_02.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="lead_vocal",
            confidence=0.92,
            suggested_filename="lead_vocal_BV_nv.dup1_02.wav",
            top_predictions=(),
            source="panns",
        )
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)

    assert result.detected_role == "backing_vocal"
    assert result.classifier_source == "cross_validated"


def test_specific_filename_role_overrides_broad_high_confidence_content(tmp_path: Path) -> None:
    path = tmp_path / "Bass_02.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="strings",
            confidence=0.92,
            suggested_filename="strings_Bass_02.wav",
            top_predictions=(),
            source="panns",
        )
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)

    assert result.detected_role == "bass"
    assert result.classifier_source == "cross_validated"


def test_medium_confidence_content_yields_to_contradicting_filename(tmp_path: Path) -> None:
    path = tmp_path / "FX1_01.wav"
    _write_wave(path, channels=2)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="backing_vocal",
            confidence=0.44,
            suggested_filename="backing_vocal_FX1_01.wav",
            top_predictions=(),
            source="panns",
        )
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)

    assert result.detected_role == "synth_fx"
    assert result.classifier_source == "cross_validated"


def test_medium_confidence_content_keeps_non_contradicting_filename(tmp_path: Path) -> None:
    path = tmp_path / "LV_Verse.wav"
    content_result = AudioContentResult(
        path=path,
        detected_instrument="vocals",
        confidence=0.5,
        suggested_filename="vocals_LV_Verse.wav",
        top_predictions=(),
        source="panns",
    )

    result = cross_validate_content_with_filename(path, content_result)

    assert result.detected_instrument == "vocals"
    assert result.source == "cross_validated"


def test_low_confidence_content_uses_filename_clue(tmp_path: Path) -> None:
    path = tmp_path / "Bass_03.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="strings",
            confidence=0.2,
            suggested_filename="strings_Bass_03.wav",
            top_predictions=(),
            source="panns",
        ),
        confidence_threshold=0.1,
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)

    assert result.detected_role == "bass"
    assert result.classifier_source == "cross_validated"


def test_folk_filename_clues_override_contradicting_medium_confidence_content(tmp_path: Path) -> None:
    chinese_path = tmp_path / "Dizi_01.wav"
    world_path = tmp_path / "Sitar_01.wav"
    chinese_result = AudioContentResult(
        path=chinese_path,
        detected_instrument="woodwinds",
        confidence=0.48,
        suggested_filename="woodwinds_Dizi_01.wav",
        top_predictions=(),
        source="panns",
    )
    world_result = AudioContentResult(
        path=world_path,
        detected_instrument="strings",
        confidence=0.48,
        suggested_filename="strings_Sitar_01.wav",
        top_predictions=(),
        source="panns",
    )

    assert cross_validate_content_with_filename(chinese_path, chinese_result).detected_instrument == "chinese_folk"
    assert cross_validate_content_with_filename(world_path, world_result).detected_instrument == "world_folk"


def test_folk_roles_map_to_pop_instruments_and_organize_as_instruments(tmp_path: Path) -> None:
    chinese_path = tmp_path / "Erhu.wav"
    world_path = tmp_path / "Koto.wav"
    _write_wave(chinese_path, channels=2)
    _write_wave(world_path, channels=2)
    pop_templates = {
        "drums": {"destination_track": "Drum", "tracks": ["Kick"]},
        "vocals": {"destination_track": "VOC", "tracks": ["LV"]},
        "instruments": {"destination_track": "INS", "tracks": ["Bass"]},
        "other": {"destination_track": "Other", "tracks": ["Other"]},
    }

    assert resolve_preset_target_role("chinese_folk", track_templates=pop_templates) == "instruments"
    assert resolve_preset_target_role("world_folk", track_templates=pop_templates) == "instruments"

    classified = [
        classify_audio_file(chinese_path, manual_overrides={"Erhu.wav": "chinese_folk"}),
        classify_audio_file(world_path, manual_overrides={"Koto.wav": "world_folk"}),
    ]
    folders = organize_classified_files(classified, root=tmp_path)

    assert [path.name for path in folders["Instruments"]] == ["Erhu.wav", "Koto.wav"]


def test_filename_semantic_clues_cover_common_sources_without_rules(tmp_path: Path) -> None:
    cases = {
        "BGV_Harmony.wav": "backing_vocal",
        "尺八_01.wav": "chinese_folk",
        "Shakuhachi_01.wav": "chinese_folk",
        "808_Sub.wav": "synth_bass",
        "Rise & Hit 01.wav": "rise_hit",
        "Trailer_Impact.wav": "rise_hit",
        "Tambourine.wav": "percussion",
        "Gran Cassa Roll.wav": "percussion",
        "percussion_loop_01.wav": "percussion",
        "French Horn 1.wav": "brass",
        "Euphonium 1.wav": "brass",
        "Bass Clarinet 1.wav": "woodwinds",
        "VI_Sus_01.wav": "strings",
        "Rhodes_Chords.wav": "keys",
    }
    for filename, expected_role in cases.items():
        path = tmp_path / filename
        _write_wave(path, channels=1)
        result = classify_audio_file(path)
        assert result.detected_role == expected_role, filename


def test_playing_technique_names_do_not_classify_by_themselves(tmp_path: Path) -> None:
    for filename in ("Sustain.wav", "Pizzicato.wav", "Tremolo.wav", "Roll.wav", "Marcato.wav"):
        path = tmp_path / filename
        _write_wave(path, channels=1)

        result = classify_audio_file(path)

        assert result.detected_role == "unknown", filename


def test_playing_technique_suffixes_do_not_change_filename_role(tmp_path: Path) -> None:
    cases = {
        "VC_Pizzicato_01.wav": "strings",
        "Vln_II_Tremolo_01.wav": "strings",
        "Horn_Marcato_01.wav": "brass",
        "Fl_Flutter_01.wav": "woodwinds",
        "Timp_Roll_01.wav": "percussion",
    }
    for filename, expected_role in cases.items():
        path = tmp_path / filename
        _write_wave(path, channels=1)

        result = classify_audio_file(path)

        assert result.detected_role == expected_role, filename


def test_content_classifier_maps_unrecognized_pop_role_to_other(tmp_path: Path) -> None:
    path = tmp_path / "Mystery.wav"
    _write_wave(path, channels=2)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="field_recording",
            confidence=0.82,
            suggested_filename="other_Mystery.wav",
            top_predictions=(),
            source="panns",
        )
    )

    result = classify_audio_file(
        path,
        [{"role": "drums", "match": {"names": ["kick"]}}],
        track_templates={
            "drums": {"destination_track": "Drum", "tracks": ["Kick"]},
            "vocals": {"destination_track": "VOC", "tracks": ["LV"]},
            "instruments": {"destination_track": "INS", "tracks": ["Bass"]},
            "other": {"destination_track": "Other", "tracks": ["Other"]},
        },
        audio_content_classifier=classifier,
    )

    assert result.detected_role == "field_recording"
    assert result.target_track == "Other"


def test_low_confidence_content_result_falls_back_to_filename_rules(tmp_path: Path) -> None:
    path = tmp_path / "Kick.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="vocals",
            confidence=0.1,
            suggested_filename="vocals_Kick.wav",
            top_predictions=(),
            source="panns",
        ),
        confidence_threshold=0.35,
    )

    result = classify_audio_file(
        path,
        [{"role": "drums", "match": {"names": ["kick"]}}],
        audio_content_classifier=classifier,
    )

    assert result.detected_role == "drums"
    assert result.confidence == "exact"
    assert result.classifier_source == "filename"


def test_classify_audio_files_accepts_content_classifier_for_scanned_files(tmp_path: Path) -> None:
    path = tmp_path / "Pad.wav"
    _write_wave(path, channels=2)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="synth_pad",
            confidence=0.81,
            suggested_filename="synth_pad_Pad.wav",
            top_predictions=(),
            source="clap",
        )
    )

    results = classify_audio_files(
        tmp_path,
        [{"role": "drums", "match": {"names": ["pad"]}}],
        track_templates={
            "drum_bed": {"destination_track": "Drum_Bed", "tracks": ["Drum_ST"]},
            "orchestra_bed": {"destination_track": "Orch_Bed", "tracks": ["Strings_Bed"]},
            "piano_bed": {"destination_track": "Piano_Bed", "tracks": ["Piano 1"]},
            "vocals": {"destination_track": "LV", "tracks": ["LV"]},
        },
        audio_content_classifier=classifier,
    )

    assert results[0].detected_role == "synth_pad"
    assert results[0].target_track == "Pad Bed"
    assert results[0].classifier_source == "cross_validated"


def test_rename_classified_files_prefixes_role_and_handles_duplicates(tmp_path: Path) -> None:
    first = tmp_path / "Audio 1.wav"
    second = tmp_path / "Audio@1.wav"
    _write_wave(first, channels=1)
    _write_wave(second, channels=1)

    mapping = rename_classified_files(
        [
            classify_audio_file(first, [{"role": "bass", "match": {"names": ["audio 1"]}}]),
            classify_audio_file(second, [{"role": "bass", "match": {"names": ["audio 1"]}}]),
        ]
    )

    assert mapping[first].name == "bass_Audio_1.wav"
    assert mapping[second].name == "bass_Audio_1_2.wav"
    assert mapping[first].exists()
    assert mapping[second].exists()
    assert not first.exists()
    assert not second.exists()


def test_solo_content_detail_uses_specific_top_prediction(tmp_path: Path) -> None:
    path = tmp_path / "Solo_02 L.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="strings",
            confidence=0.82,
            suggested_filename="strings_Solo_02_L.wav",
            top_predictions=(
                AudioPrediction("Music", 0.9),
                AudioPrediction("Violin, fiddle", 0.82),
                AudioPrediction("Cello", 0.4),
            ),
            source="panns",
        )
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)

    assert result.detected_role == "solo"
    assert result.detected_detail == "violin"


def test_rename_classified_solo_files_includes_detected_detail(tmp_path: Path) -> None:
    path = tmp_path / "Solo_02 L.wav"
    _write_wave(path, channels=1)
    classifier = FakeContentClassifier(
        AudioContentResult(
            path=path,
            detected_instrument="strings",
            confidence=0.82,
            suggested_filename="strings_Solo_02_L.wav",
            top_predictions=(AudioPrediction("Violin, fiddle", 0.82),),
            source="panns",
        )
    )

    result = classify_audio_file(path, audio_content_classifier=classifier)
    mapping = rename_classified_files([result])

    assert mapping[path].name == "solo_violin_Solo_02_L.wav"


def test_organize_classified_files_moves_renamed_files_into_role_folders(tmp_path: Path) -> None:
    vocal = tmp_path / "LV.wav"
    fx = tmp_path / "FX.wav"
    _write_wave(vocal, channels=1)
    _write_wave(fx, channels=2)
    classified = [
        classify_audio_file(vocal, [{"role": "lead_vocal", "match": {"names": ["lv"]}}]),
        classify_audio_file(fx, [{"role": "synth_fx", "match": {"names": ["fx"]}}]),
    ]
    mapping = rename_classified_files(classified)

    folders = organize_classified_files(classified, path_mapping=mapping, root=tmp_path)

    assert [path.name for path in folders["Vocals"]] == ["lead_vocal_LV.wav"]
    assert [path.name for path in folders["Instruments"]] == ["synth_fx_FX.wav"]
    assert (tmp_path / "Vocals" / "lead_vocal_LV.wav").exists()
    assert (tmp_path / "Instruments" / "synth_fx_FX.wav").exists()


def test_classify_audio_file_treats_bvs_as_backing_vocal(tmp_path: Path) -> None:
    path = tmp_path / "BVs_01.wav"
    _write_wave(path, channels=1)

    result = classify_audio_file(path)

    assert result.detected_role == "backing_vocal"
    assert result.target_track == "Backing Vocal"


def test_classify_audio_file_treats_numbered_bv_sides_as_backing_vocal(tmp_path: Path) -> None:
    for name in ("BV1_L.wav", "unknown_BV2_R.wav", "BGV3.wav"):
        _write_wave(tmp_path / name, channels=1)

    results = [classify_audio_file(tmp_path / name) for name in ("BV1_L.wav", "unknown_BV2_R.wav", "BGV3.wav")]

    assert [result.detected_role for result in results] == ["backing_vocal", "backing_vocal", "backing_vocal"]


def _write_wave(path: Path, *, channels: int, framerate: int = 48000, frames: int = 4800) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(3)
        handle.setframerate(framerate)
        handle.writeframes(b"\x00\x00\x00" * channels * frames)
