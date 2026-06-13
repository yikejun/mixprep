from __future__ import annotations

from pathlib import Path

from mixprep.classify_files import ClassifiedAudioFile
from mixprep.template_import_plan import plan_template_imports, template_import_plan_to_dict


def test_plan_template_imports_prefers_existing_empty_audio_slots() -> None:
    plan = plan_template_imports(
        _template_index(),
        [
            ClassifiedAudioFile(Path("Kick In.wav"), 1, 1.0, "drums", "Drum", "exact"),
            ClassifiedAudioFile(Path("Lead Vox.wav"), 1, 1.0, "lead_vocal", "Lead Vocal", "exact"),
        ],
    )

    assert plan.existing_track_count == 2
    assert plan.imports[0].action == "use_existing_track"
    assert plan.imports[0].target_track_name == "KK_IN"
    assert plan.imports[0].route_signalpath_id == "sp-drum"
    assert plan.imports[1].target_track_name == "LV_Verse"
    assert plan.imports[1].route_signalpath_id == "sp-vocal"


def test_plan_template_imports_creates_track_when_existing_slot_is_unavailable() -> None:
    plan = plan_template_imports(
        _template_index(with_guitar_slot=False),
        [ClassifiedAudioFile(Path("Acoustic Strum.wav"), 2, 1.0, "acoustic_guitar", "Guitar", "exact")],
    )

    assert plan.create_track_count == 1
    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.create_track_name == "AcouStru"
    assert item.create_track_format == "TFormat_Stereo"
    assert item.route_reference_track_name == "AGTA_Bus"
    assert item.route_signalpath_id == "sp-music"


def test_plan_template_imports_does_not_use_existing_track_with_channel_mismatch() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [ClassifiedAudioFile(Path("EG_01.wav"), 2, 1.0, "rhythm_guitar", "Guitar", "exact")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.create_track_format == "TFormat_Stereo"
    assert item.target_track_name is None


def test_plan_template_imports_keeps_hihat_and_floor_tom_targets_distinct() -> None:
    index = {
        "label": "pop",
        "tracks": [
            _track("HH", "TType_Audio", 1, "sp-hh", parent="Drum"),
            _track("T3", "TType_Audio", 1, "sp-t3", parent="Drum"),
        ],
    }

    plan = plan_template_imports(
        index,
        [
            ClassifiedAudioFile(Path("HH_01.wav"), 1, 1.0, "drums", "Drum", "filename"),
            ClassifiedAudioFile(Path("FTom_01.wav"), 1, 1.0, "drums", "Drum", "filename"),
        ],
    )

    assert plan.imports[0].target_track_name == "HH"
    assert plan.imports[1].target_track_name == "T3"


def test_plan_template_imports_generates_routing_folder_for_empty_template() -> None:
    plan = plan_template_imports(
        {"label": "empty", "tracks": []},
        [ClassifiedAudioFile(Path("Kick In.wav"), 1, 1.0, "drums", "Drum", "exact")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "Drum"
    assert item.target_folder_action == "create_routing_folder"
    assert item.route_signalpath_id is None
    assert item.route_reference_track_name == "Drum"
    assert item.route_signalpath_source == "ui_named_output_bus"
    assert "no_receiver_candidate_found" not in item.warnings
    assert "receiver_has_no_captured_output" not in item.warnings


def test_plan_template_imports_does_not_route_vocals_to_effect_returns() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False, with_vocal_effect_returns=True),
        [ClassifiedAudioFile(Path("backing_vocal_SAMPLER_2_01.wav"), 2, 1.0, "backing_vocal", "Vocals", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "BV"
    assert item.route_reference_track_name == "BV"
    assert item.route_signalpath_id == "sp-bv-input"
    assert item.route_signalpath_source == "child_audio_outputs"
    assert "receiver_has_no_captured_output" not in item.warnings


def test_plan_template_imports_routes_created_backing_vocals_to_bv_when_lv_exists() -> None:
    index = {
        "label": "pop",
        "tracks": [
            _track("LV", "TType_RoutingFolder", 2, "sp-voc"),
            _track("LV_Verse", "TType_Audio", 1, "sp-lv-input", parent="LV"),
            _track("BV", "TType_RoutingFolder", 2, "sp-voc"),
            _track("BV 1", "TType_Audio", 1, "sp-bv-input", parent="BV"),
        ],
    }
    index["tracks"][-1]["contains_clips"] = True

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("BV_nv.dup2_01.wav"), 1, 1.0, "backing_vocal", "Backing Vocal", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "BV"
    assert item.route_reference_track_name == "BV"
    assert item.route_signalpath_id == "sp-bv-input"


def test_plan_template_imports_infers_aux_input_from_sibling_audio_outputs() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False, with_rhythm_guitar_bus=True),
        [ClassifiedAudioFile(Path("EG_01.wav"), 2, 1.0, "rhythm_guitar", "Guitar", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "EGTA"
    assert item.create_after_track_name == "RythGTA_Bus"
    assert item.route_reference_track_name == "RythGTA_Bus"
    assert item.route_signalpath_id == "sp-ryth"
    assert item.route_signalpath_source == "sibling_audio_outputs"


def test_plan_template_imports_keeps_pop_drum_cymbals_and_loops_on_drum_bus() -> None:
    plan = plan_template_imports(
        _pop_review_index(),
        [
            ClassifiedAudioFile(Path("Cymbals_01.wav"), 2, 1.0, "drums", "Drum", "filename"),
            ClassifiedAudioFile(Path("loop_2_01.wav"), 2, 1.0, "drums", "Drum", "filename"),
        ],
    )

    assert [(item.action, item.target_track_name, item.target_folder_name, item.route_reference_track_name) for item in plan.imports] == [
        ("create_audio_track", None, "Drum", "Drum"),
        ("create_audio_track", None, "Drum", "Drum"),
    ]
    assert {item.route_signalpath_id for item in plan.imports} == {"sp-drum-general"}


def test_plan_template_imports_routes_pop_main_pairs_to_existing_main_aux() -> None:
    plan = plan_template_imports(
        _pop_review_index(),
        [
            ClassifiedAudioFile(Path("DeccaL .dup1_02.wav"), 1, 1.0, "main_pair", "Main Pair", "filename"),
            ClassifiedAudioFile(Path("StLR _03.wav"), 2, 1.0, "main_pair", "Main Pair", "filename"),
        ],
    )

    assert [
        (
            item.target_folder_name,
            item.create_after_track_name,
            item.route_reference_track_name,
            item.route_signalpath_id,
            item.route_signalpath_source,
        )
        for item in plan.imports
    ] == [
        ("Double", "Main 2", "Main 2", None, "ui_main_aux_input_bus"),
        ("First", "Main 1", "Main 1", None, "ui_main_aux_input_bus"),
    ]
    assert all("empty_folder_requires_ui_nesting" not in item.warnings for item in plan.imports)


def test_plan_template_imports_routes_pop_orchestral_roles_to_section_folders() -> None:
    plan = plan_template_imports(
        _pop_review_index(),
        [
            ClassifiedAudioFile(Path("Horn III IV_1_01.wav"), 2, 1.0, "brass", "Brass", "filename"),
            ClassifiedAudioFile(Path("Timp_1_01.wav"), 2, 1.0, "percussion", "Drum", "filename"),
            ClassifiedAudioFile(Path("percussion_loop_01.wav"), 2, 1.0, "percussion", "Drum", "filename"),
            ClassifiedAudioFile(Path("Vln I Sustain_01.wav"), 2, 1.0, "strings", "Strings", "filename"),
        ],
    )

    assert [
        (item.target_folder_name, item.create_after_track_name, item.route_reference_track_name, item.route_signalpath_source)
        for item in plan.imports
    ] == [
        ("Brass", "Brass", "INS", "global_instrumental_stem"),
        ("Prec", "Prec", "INS", "global_instrumental_stem"),
        ("Prec", "Prec", "INS", "global_instrumental_stem"),
        ("First", "VC 1", "First", "child_audio_outputs"),
    ]
    assert "empty_folder_requires_ui_nesting" in plan.imports[0].warnings
    assert "empty_folder_requires_ui_nesting" in plan.imports[1].warnings
    assert "empty_folder_requires_ui_nesting" not in plan.imports[3].warnings


def test_plan_template_imports_matches_pop_string_chairs_and_passes() -> None:
    plan = plan_template_imports(
        _pop_review_index(),
        [
            ClassifiedAudioFile(Path("VC .dup1_02.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("VC .dup2_03.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("Vla .dub2_03.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("Vi2 .dup1_02.wav"), 1, 1.0, "strings", "Strings", "filename"),
        ],
    )

    assert [item.target_track_name for item in plan.imports] == ["VC 2", "VC 3", "VA 3", "V2 2"]


def test_plan_template_imports_keeps_orchestral_parts_on_matching_existing_tracks() -> None:
    index = {
        "label": "pop",
        "tracks": [
            _track("Strings", "TType_RoutingFolder", 2, "sp-ins"),
            _track("First", "TType_RoutingFolder", 2, "sp-strings", parent="Strings"),
            _track("V1 1", "TType_Audio", 1, "sp-v1", parent="First"),
            _track("V2 1", "TType_Audio", 1, "sp-v2", parent="First"),
            _track("VA 1", "TType_Audio", 1, "sp-va", parent="First"),
            _track("VC 1", "TType_Audio", 1, "sp-vc", parent="First"),
            _track("VC 2", "TType_Audio", 1, "sp-vc", parent="First"),
            _track("Brass", "TType_RoutingFolder", 2, "sp-ins"),
            _track("Horn 1", "TType_Audio", 1, "sp-horn", parent="Brass"),
            _track("Trumpet 1", "TType_Audio", 1, "sp-tp", parent="Brass"),
            _track("WW", "TType_RoutingFolder", 2, "sp-ins"),
            _track("Fl 1", "TType_Audio", 1, "sp-fl", parent="WW"),
            _track("Ob 1", "TType_Audio", 1, "sp-ob", parent="WW"),
            _track("Perc", "TType_RoutingFolder", 2, "sp-ins"),
            _track("Timp 1", "TType_Audio", 1, "sp-timp", parent="Perc"),
            _track("Cymbal 1", "TType_Audio", 1, "sp-cym", parent="Perc"),
        ],
    }

    plan = plan_template_imports(
        index,
        [
            ClassifiedAudioFile(Path("VC_Sus_01.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("VC_Pizzicato_02.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("Vla_Sustain_01.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("VI_Sus_01.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("Vln_II_Tremolo_01.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("Horn_Marcato_01.wav"), 1, 1.0, "brass", "Brass", "filename"),
            ClassifiedAudioFile(Path("Fl_Flutter_01.wav"), 1, 1.0, "woodwinds", "Woodwinds", "filename"),
            ClassifiedAudioFile(Path("Timp_Roll_01.wav"), 1, 1.0, "percussion", "Percussion", "filename"),
        ],
    )

    assert [item.target_track_name for item in plan.imports] == [
        "VC 1",
        "VC 2",
        "VA 1",
        "V1 1",
        "V2 1",
        "Horn 1",
        "Fl 1",
        "Timp 1",
    ]


def test_plan_template_imports_warns_about_existing_no_output_slots() -> None:
    plan = plan_template_imports(
        _template_index(),
        [ClassifiedAudioFile(Path("Double Bass.wav"), 1, 1.0, "double_bass", "DB", "exact")],
    )

    assert plan.imports[0].target_track_name == "DB 1"
    assert "target_track_has_no_captured_output" in plan.imports[0].warnings
    assert "audio_targets_with_no_output:DB 1" in plan.warnings


def test_template_import_plan_to_dict_serializes_summary() -> None:
    plan = plan_template_imports(
        _template_index(),
        [ClassifiedAudioFile(Path("Kick In.wav"), 1, 1.0, "drums", "Drum", "exact")],
    )

    data = template_import_plan_to_dict(plan)

    assert data["summary"]["import_count"] == 1
    assert data["imports"][0]["target_track_name"] == "KK_IN"


def test_template_import_plan_to_dict_serializes_detected_detail() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [ClassifiedAudioFile(Path("Solo_02 L.wav"), 1, 1.0, "solo", "Solo", "filename", detected_detail="violin")],
    )

    data = template_import_plan_to_dict(plan)

    assert data["imports"][0]["detected_role"] == "solo"
    assert data["imports"][0]["detected_detail"] == "violin"


def test_plan_template_imports_handles_pop_specific_slots() -> None:
    plan = plan_template_imports(
        _pop_index(),
        [
            ClassifiedAudioFile(Path("Kick In.wav"), 1, 1.0, "drums", "Drum", "exact"),
            ClassifiedAudioFile(Path("Electric Rhythm L.wav"), 1, 1.0, "electric_guitar", "Guitar", "exact"),
        ],
    )

    assert [item.target_track_name for item in plan.imports] == ["KK_IN", "EGTA_RythL"]


def test_plan_template_imports_handles_classical_existing_and_new_targets() -> None:
    plan = plan_template_imports(
        _classical_index(),
        [
            ClassifiedAudioFile(Path("Vi1_01.wav"), 1, 1.0, "strings", "Strings", "exact"),
            ClassifiedAudioFile(Path("Cb_01.wav"), 1, 1.0, "strings", "Strings", "exact"),
            ClassifiedAudioFile(Path("Fl1_01.wav"), 1, 1.0, "woodwinds", "Woodwinds", "exact"),
            ClassifiedAudioFile(Path("Brass1_01-L.wav"), 1, 1.0, "brass", "Brass", "exact"),
            ClassifiedAudioFile(Path("Piano.L.wav"), 1, 1.0, "piano", "Piano", "exact"),
        ],
    )

    assert plan.imports[0].target_track_name == "V1 1"
    assert plan.imports[1].target_track_name == "DB 1"
    assert plan.imports[2].action == "create_audio_track"
    assert plan.imports[2].route_reference_track_name == "WW_Frist"
    assert plan.imports[3].route_reference_track_name == "BS_Frist"
    assert plan.imports[4].route_reference_track_name == "Piano"


def test_plan_template_imports_can_fill_existing_stereo_track_from_lr_pair() -> None:
    index = _classical_index()
    index["tracks"].append(_track("Piano ST", "TType_Audio", 2, "sp-piano-input", parent="Piano"))

    plan = plan_template_imports(
        index,
        [
            ClassifiedAudioFile(Path("Piano.L.wav"), 1, 1.0, "piano", "Piano", "exact"),
            ClassifiedAudioFile(Path("Piano.R.wav"), 1, 1.0, "piano", "Piano", "exact"),
        ],
    )

    assert [item.action for item in plan.imports] == ["use_existing_track", "use_existing_track"]
    assert [item.target_track_name for item in plan.imports] == ["Piano ST", "Piano ST"]


def test_plan_template_imports_routes_new_audio_into_routing_folder_child_bus() -> None:
    plan = plan_template_imports(
        _classical_index(),
        [ClassifiedAudioFile(Path("Fl2_01.wav"), 1, 1.0, "woodwinds", "Woodwinds", "exact")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.create_track_name == "Fl2_01"
    assert item.route_reference_track_name == "WW_Frist"
    assert item.route_signalpath_id == "sp-ww-first-input"
    assert item.route_signalpath_source == "child_main_receiver_output"


def test_plan_template_imports_routes_section_lr_pairs_to_section_main_aux() -> None:
    index = _classical_index()
    index["tracks"].append(_track("ST_Main 1", "TType_Aux", 2, "sp-st-main-input", parent="ST_Frist"))

    plan = plan_template_imports(
        index,
        [
            ClassifiedAudioFile(Path("StringsL.wav"), 1, 1.0, "strings", "Strings", "filename"),
            ClassifiedAudioFile(Path("StringsR.wav"), 1, 1.0, "strings", "Strings", "filename"),
        ],
    )

    assert [item.target_folder_name for item in plan.imports] == ["ST_Frist", "ST_Frist"]
    assert [item.route_reference_track_name for item in plan.imports] == ["ST_Main 1", "ST_Main 1"]
    assert [item.route_signalpath_source for item in plan.imports] == ["ui_named_output_bus", "ui_named_output_bus"]


def test_plan_template_imports_uses_receiver_input_paths_across_sections() -> None:
    cases = [
        ("Fl1_01.wav", "woodwinds", "WW_Frist", "sp-ww-first-input"),
        ("Fl2_01.wav", "woodwinds", "WW_Frist", "sp-ww-first-input"),
        ("Fl3_01.wav", "woodwinds", "WW_Frist", "sp-ww-first-input"),
        ("Brass1_01-L.wav", "brass", "BS_Frist", "sp-bs-first-input"),
        ("Brass2_01-L.wav", "brass", "BS_Frist", "sp-bs-first-input"),
        ("Brass3_01-L.wav", "brass", "BS_Frist", "sp-bs-first-input"),
        ("Piano_01.wav", "piano", "Piano", "sp-piano-input"),
    ]

    for filename, role, receiver_name, expected_signalpath in cases:
        plan = plan_template_imports(
            _classical_index(),
            [ClassifiedAudioFile(Path(filename), 1, 1.0, role, role.title(), "exact")],
        )
        item = plan.imports[0]
        assert item.action == "create_audio_track", filename
        assert item.route_reference_track_name == receiver_name, filename
        assert item.route_signalpath_id == expected_signalpath, filename
        assert item.route_signalpath_source == "child_main_receiver_output", filename


def test_plan_template_imports_uses_explicit_duplicate_semantics_for_orchestral_passes() -> None:
    cases = [
        ("Fl_dup.1_01.wav", "woodwinds", "WW_Double", "sp-ww-double-input"),
        ("Fl_dub.2_01.wav", "woodwinds", "WW_Trible", "sp-ww-trible-input"),
        ("Brass_duplicate.1_01-L.wav", "brass", "BS_Double", "sp-bs-double-input"),
        ("Brass_double_01-L.wav", "brass", "BS_Double", "sp-bs-double-input"),
        ("Brass_triple_01-L.wav", "brass", "BS_Trible", "sp-bs-trible-input"),
    ]

    for filename, role, receiver_name, expected_signalpath in cases:
        plan = plan_template_imports(
            _classical_index(),
            [ClassifiedAudioFile(Path(filename), 1, 1.0, role, role.title(), "exact")],
        )
        item = plan.imports[0]
        assert item.route_reference_track_name == receiver_name, filename
        assert item.route_signalpath_id == expected_signalpath, filename


def test_plan_template_imports_never_uses_receiver_parent_output_when_child_input_exists() -> None:
    index = _classical_index()
    receiver_by_name = {track["name"]: track for track in index["tracks"] if track["type"] in {"TType_Aux", "TType_RoutingFolder"}}
    audio_files = [
        ClassifiedAudioFile(Path("Fl1_01.wav"), 1, 1.0, "woodwinds", "Woodwinds", "exact"),
        ClassifiedAudioFile(Path("Fl2_01.wav"), 1, 1.0, "woodwinds", "Woodwinds", "exact"),
        ClassifiedAudioFile(Path("Brass1_01-L.wav"), 1, 1.0, "brass", "Brass", "exact"),
        ClassifiedAudioFile(Path("Brass2_01-L.wav"), 1, 1.0, "brass", "Brass", "exact"),
        ClassifiedAudioFile(Path("Piano_01.wav"), 1, 1.0, "piano", "Piano", "exact"),
    ]

    plan = plan_template_imports(index, audio_files)

    for item in plan.imports:
        receiver = receiver_by_name[item.route_reference_track_name]
        assert item.route_signalpath_source == "child_main_receiver_output"
        assert item.route_signalpath_id != receiver["main_output_signalpath_id"]


def test_plan_template_imports_routes_ordinary_music_folders_to_ins_stem() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [ClassifiedAudioFile(Path("Piano Melody.wav"), 1, 1.0, "piano", "Piano", "exact")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.route_reference_track_name == "INS"
    assert item.target_folder_name == "Piano"
    assert item.target_folder_action == "use_existing_folder"
    assert item.route_signalpath_id == "sp-ins-input"
    assert item.route_signalpath_source == "global_instrumental_stem"


def test_plan_template_imports_creates_missing_semantic_folder_to_ins_stem() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [ClassifiedAudioFile(Path("Dizi_01.wav"), 1, 1.0, "chinese_folk", "Chinese Folk", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "民乐"
    assert item.target_folder_action == "create_routing_folder"
    assert item.route_reference_track_name == "民乐"
    assert item.route_signalpath_id == "sp-ins-input"
    assert item.route_signalpath_source == "global_instrumental_stem"


def test_plan_template_imports_creates_missing_rise_hit_folder_to_ins_stem() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [ClassifiedAudioFile(Path("Rise & Hit 01.wav"), 2, 1.0, "rise_hit", "Rise & Hit", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "Rise & Hit"
    assert item.target_folder_action == "create_routing_folder"
    assert item.route_reference_track_name == "Rise & Hit"
    assert item.route_signalpath_id == "sp-ins-input"
    assert item.route_signalpath_source == "global_instrumental_stem"


def test_plan_template_imports_uses_existing_rise_hit_or_fx_folder() -> None:
    index = _pop_index(with_piano_slot=False)
    index["tracks"].append(_track("FX", "TType_BasicFolder", 0, None))

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("Impact_01.wav"), 2, 1.0, "rise_hit", "Rise & Hit", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "FX"
    assert item.target_folder_action == "use_existing_folder"
    assert item.route_reference_track_name == "INS"
    assert item.route_signalpath_id == "sp-ins-input"


def test_plan_template_imports_routes_unknown_files_to_other_folder() -> None:
    index = _pop_index(with_piano_slot=False)
    index["tracks"].append(_track("Other", "TType_BasicFolder", 0, None))

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("Mystery_01.wav"), 2, 1.0, "unknown", "Other", "fallback")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "Other"
    assert item.target_folder_action == "use_existing_folder"
    assert item.route_reference_track_name == "INS"
    assert item.route_signalpath_id == "sp-ins-input"


def test_plan_template_imports_ignores_channel_suffix_as_semantic_match() -> None:
    index = {
        "label": "classical",
        "tracks": [
            _track("Reverb_ER", "TType_BasicFolder", 0, None),
            _track("Mastering", "TType_RoutingFolder", 2, "sp-master"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("AB_02 R.wav"), 1, 1.0, "main_pair", "Main Pair", "filename")],
    )

    item = plan.imports[0]
    assert item.route_reference_track_name != "Reverb_ER"
    assert item.target_folder_name == "Main"
    assert "no_receiver_candidate_found" in item.warnings


def test_plan_template_imports_does_not_route_main_pair_to_generic_main_aux() -> None:
    index = {
        "label": "classical",
        "tracks": [
            _track("Strings", "TType_RoutingFolder", 2, "sp-master"),
            _track("ST_Frist", "TType_RoutingFolder", 2, "sp-strings", parent="Strings"),
            _track("ST_Main 1", "TType_Aux", 2, "sp-st-main", parent="ST_Frist"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("AB_02 R.wav"), 1, 1.0, "main_pair", "Main Pair", "filename")],
    )

    item = plan.imports[0]
    assert item.route_reference_track_name is None
    assert item.target_folder_name == "Main"
    assert item.target_folder_action == "create_basic_folder"
    assert "no_receiver_candidate_found" in item.warnings


def test_plan_template_imports_routes_main_pair_to_matching_main_aux() -> None:
    index = {
        "label": "classical",
        "tracks": [
            _track("AB", "TType_RoutingFolder", 2, "sp-master"),
            _track("AB_Main", "TType_Aux", 2, "sp-ab-main", parent="AB", ui_input="AB"),
            _track("Strings", "TType_RoutingFolder", 2, "sp-master"),
            _track("ST_Main 1", "TType_Aux", 2, "sp-st-main", parent="Strings"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("AB_02 R.wav"), 1, 1.0, "main_pair", "Main Pair", "filename")],
    )

    item = plan.imports[0]
    assert item.route_reference_track_name == "AB"
    assert item.route_signalpath_id is None
    assert item.route_signalpath_source == "ui_main_aux_input_bus"


def test_plan_template_imports_can_route_receiver_by_ui_input_name_without_signalpath() -> None:
    index = {
        "label": "custom",
        "tracks": [
            _track("FX", "TType_RoutingFolder", 2, None, ui_input="FX"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("FX_Whoosh_01.wav"), 2, 1.0, "synth_fx", "FX", "filename")],
    )

    item = plan.imports[0]
    assert item.target_folder_name == "FX"
    assert item.route_reference_track_name == "FX"
    assert item.route_signalpath_id is None
    assert item.route_signalpath_source == "ui_named_output_bus"
    assert "receiver_has_no_captured_output" not in item.warnings


def test_plan_template_imports_uses_baji_classical_default_folders() -> None:
    index = _pop_index(with_piano_slot=False)

    plan = plan_template_imports(
        index,
        [
            ClassifiedAudioFile(Path("AB_02 L.wav"), 1, 1.0, "main_pair", "Main Pair", "filename"),
            ClassifiedAudioFile(Path("Solo_02 L.wav"), 1, 1.0, "solo", "Solo", "filename"),
            ClassifiedAudioFile(Path("Harpsichord_02 L.wav"), 1, 1.0, "harpsichord", "Piano", "filename"),
        ],
    )

    assert [item.target_folder_name for item in plan.imports] == ["Main", "Solo", "Harpsichord"]
    assert [item.route_reference_track_name for item in plan.imports] == ["Main", "Solo", "INS"]


def test_plan_template_imports_handles_unresolved_create_without_receiver() -> None:
    plan = plan_template_imports(
        {"label": "empty", "tracks": []},
        [ClassifiedAudioFile(Path("Mystery.wav"), 2, 1.0, "unknown", "Other", "fallback")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.parent_folder_name == "Other"
    assert item.target_folder_name == "Other"
    assert item.target_folder_action == "create_routing_folder"
    assert item.route_signalpath_id is None
    assert item.route_reference_track_name == "Other"
    assert item.route_signalpath_source == "ui_named_output_bus"
    assert "no_receiver_candidate_found" not in item.warnings


def test_plan_template_imports_nonempty_template_unresolved_uses_default_folder_route() -> None:
    plan = plan_template_imports(
        _classical_index(),
        [ClassifiedAudioFile(Path("voc.wav"), 1, 1.0, "vocals", "Vocals", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "Vocals"
    assert item.target_folder_action == "create_routing_folder"
    assert item.route_signalpath_id is None
    assert item.route_reference_track_name == "Vocals"
    assert item.route_signalpath_source == "ui_named_output_bus"
    assert "no_receiver_candidate_found" not in item.warnings


def test_plan_template_imports_routes_atmos_ordinary_folders_to_bed() -> None:
    plan = plan_template_imports(
        _atmos_index(),
        [ClassifiedAudioFile(Path("Dizi_01.wav"), 1, 1.0, "unknown", "Other", "fallback")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "民乐"
    assert item.target_folder_action == "use_existing_folder"
    assert item.route_reference_track_name == "Bed 1-10"
    assert item.route_signalpath_id == "sp-bed"
    assert item.route_signalpath_source == "global_atmos_bed"


def test_plan_template_imports_routes_classical_missing_folders_to_mastering_stem() -> None:
    plan = plan_template_imports(
        _classical_index(),
        [
            ClassifiedAudioFile(Path("AB_02 L.wav"), 1, 1.0, "main_pair", "Main Pair", "filename"),
            ClassifiedAudioFile(Path("Solo_02 L.wav"), 1, 1.0, "solo", "Solo", "filename", detected_detail="violin"),
            ClassifiedAudioFile(Path("Bass_02.wav"), 1, 1.0, "bass", "Bass", "filename"),
        ],
    )

    created = [item for item in plan.imports if item.action == "create_audio_track"]
    assert [item.target_folder_name for item in created] == ["Main", "Solo", "Bass"]
    assert [item.route_reference_track_name for item in created] == ["Main", "Solo", "Bass"]
    assert [item.route_signalpath_id for item in created] == ["sp-master", "sp-master", "sp-master"]
    assert [item.route_signalpath_source for item in created] == ["global_classical_music_stem"] * 3


def test_plan_template_imports_falls_back_to_classical_stem_when_receiver_has_no_input() -> None:
    index = _classical_index()
    index["tracks"] = [track for track in index["tracks"] if track["name"] != "Piano_Main"]

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("Harpsichord_02 L.wav"), 1, 1.0, "harpsichord", "Piano", "filename")],
    )

    item = plan.imports[0]
    assert item.target_folder_name == "Harpsichord"
    assert item.route_reference_track_name == "Mastering"
    assert item.route_signalpath_id == "sp-master"
    assert item.route_signalpath_source == "global_classical_music_stem"


def test_plan_template_imports_sets_pan_for_created_tracks_from_names() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [
            ClassifiedAudioFile(Path("Pad_LL.wav"), 1, 1.0, "synth_pad", "Pad", "filename"),
            ClassifiedAudioFile(Path("Pad_LC.wav"), 1, 1.0, "synth_pad", "Pad", "filename"),
            ClassifiedAudioFile(Path("Pad_C.wav"), 1, 1.0, "synth_pad", "Pad", "filename"),
            ClassifiedAudioFile(Path("Pad_RC.wav"), 1, 1.0, "synth_pad", "Pad", "filename"),
            ClassifiedAudioFile(Path("Pad_RR.wav"), 1, 1.0, "synth_pad", "Pad", "filename"),
            ClassifiedAudioFile(Path("男伴唱1R_01.L.wav"), 1, 1.0, "backing_vocal", "BV", "filename"),
        ],
    )

    assert [item.pan_position for item in plan.imports] == [-100, -50, 0, 50, 100, 100]
    assert {item.pan_rule for item in plan.imports} == {"filename_position"}


def test_plan_template_imports_alternates_created_rhythm_guitar_pan() -> None:
    plan = plan_template_imports(
        {"label": "pop", "tracks": [_track("INS", "TType_Aux", 2, "sp-master")]},
        [
            ClassifiedAudioFile(Path("Rhythm Guitar A.wav"), 1, 1.0, "rhythm_guitar", "Guitar", "filename"),
            ClassifiedAudioFile(Path("Rhythm Guitar B.wav"), 1, 1.0, "rhythm_guitar", "Guitar", "filename"),
            ClassifiedAudioFile(Path("Rhythm Guitar D.wav"), 1, 1.0, "rhythm_guitar", "Guitar", "filename"),
        ],
    )

    assert [item.pan_position for item in plan.imports] == [-100, 100, -100]
    assert [item.pan_rule for item in plan.imports] == ["rhythm_guitar_pair"] * 3


def test_plan_template_imports_leaves_existing_track_pan_unmanaged() -> None:
    plan = plan_template_imports(
        _classical_index(),
        [ClassifiedAudioFile(Path("Vi1_L.wav"), 1, 1.0, "strings", "Strings", "exact")],
    )

    assert plan.imports[0].action == "use_existing_track"
    assert plan.imports[0].pan_position is None
    assert plan.imports[0].pan_rule is None


def test_plan_template_imports_leaves_multichannel_created_track_pan_unmanaged() -> None:
    plan = plan_template_imports(
        _pop_index(with_piano_slot=False),
        [ClassifiedAudioFile(Path("Pad_L.wav"), 2, 1.0, "synth_pad", "Pad", "filename")],
    )

    assert plan.imports[0].action == "create_audio_track"
    assert plan.imports[0].create_track_format == "TFormat_Stereo"
    assert plan.imports[0].pan_position is None
    assert plan.imports[0].pan_rule is None


def test_plan_template_imports_keeps_unknown_in_other_even_with_amb_name() -> None:
    index = {
        "label": "pop",
        "tracks": [
            _track("First", "TType_RoutingFolder", 2, "sp-strings"),
            _track("Amb 1", "TType_Aux", 2, "sp-amb", parent="First"),
            _track("Other", "TType_RoutingFolder", 2, "sp-master"),
            _track("Audio 1", "TType_Audio", 2, "sp-other", parent="Other"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("AMB_01.wav"), 2, 1.0, "unknown", "Other", "fallback")],
    )

    item = plan.imports[0]
    assert item.target_folder_name == "Other"
    assert item.route_reference_track_name == "Other"


def test_plan_template_imports_does_not_route_backing_vocal_to_lv_receiver() -> None:
    index = {
        "label": "atmos",
        "tracks": [
            _track("LV", "TType_RoutingFolder", 2, "sp-bed"),
            _track("BV_Bed", "TType_RoutingFolder", 2, "sp-bed"),
            _track("BV 1", "TType_Audio", 2, "sp-bv", parent="BV_Bed"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("SAMPLER_2_01.wav"), 2, 1.0, "backing_vocal", "Backing Vocal", "content")],
    )

    item = plan.imports[0]
    assert item.target_folder_name == "BV_Bed"
    assert item.route_reference_track_name != "LV"


def test_plan_template_imports_keeps_fx_out_of_brass_or_piano_slots() -> None:
    index = {
        "label": "atmos",
        "tracks": [
            _track("Piano_Bed", "TType_RoutingFolder", 2, "sp-bed"),
            _track("Piano 1", "TType_Audio", 2, "sp-bed", parent="Piano_Bed"),
            _track("Brass_Bed", "TType_RoutingFolder", 2, "sp-bed"),
            _track("TP", "TType_Audio", 2, "sp-bed", parent="Brass_Bed"),
            _track("FX 1", "TType_BasicFolder", 0, None),
            _track("FX", "TType_Audio", 1, "sp-fx", parent="FX 1"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("FX6_01.wav"), 2, 1.0, "synth_fx", "FX", "filename")],
    )

    item = plan.imports[0]
    assert item.target_folder_name == "FX 1"
    assert item.route_reference_track_name == "FX 1"


def test_plan_template_imports_prefers_existing_rise_hit_slot() -> None:
    index = {
        "label": "atmos",
        "tracks": [
            _track("FX 1", "TType_BasicFolder", 0, None),
            _track("FX", "TType_Audio", 1, "sp-fx", parent="FX 1"),
            _track("R&H 1", "TType_BasicFolder", 0, None),
            _track("R&H", "TType_Audio", 2, "sp-fx", parent="R&H 1"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("Hit_1_01.wav"), 1, 1.0, "rise_hit", "Rise & Hit", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "use_existing_track"
    assert item.target_track_name == "R&H"


def test_plan_template_imports_uses_existing_horn_slot_despite_channel_mismatch() -> None:
    index = {
        "label": "atmos",
        "tracks": [
            _track("Brass_Bed", "TType_RoutingFolder", 2, "sp-bed"),
            _track("Horn", "TType_Audio", 2, "sp-horn", parent="Brass_Bed"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("Horn_III_IV_1_01.wav"), 1, 1.0, "brass", "Brass", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "use_existing_track"
    assert item.target_track_name == "Horn"


def test_plan_template_imports_keeps_percussion_out_of_pad_slot() -> None:
    index = {
        "label": "atmos",
        "tracks": [
            _track("PAD_Bed", "TType_RoutingFolder", 2, "sp-bed"),
            _track("Pad", "TType_Audio", 2, "sp-pad", parent="PAD_Bed"),
            _track("Prec_Bed", "TType_RoutingFolder", 2, "sp-bed"),
            _track("SN_Orch", "TType_Audio", 1, "sp-prec", parent="Prec_Bed"),
        ],
    }

    plan = plan_template_imports(
        index,
        [ClassifiedAudioFile(Path("percussion_loop_01.wav"), 2, 1.0, "percussion", "Percussion", "filename")],
    )

    item = plan.imports[0]
    assert item.action == "create_audio_track"
    assert item.target_folder_name == "Prec_Bed"
    assert item.route_reference_track_name == "Prec_Bed"


def test_plan_template_imports_pans_main_pair_compact_channel_suffixes() -> None:
    plan = plan_template_imports(
        _classical_index(),
        [
            ClassifiedAudioFile(Path("DeccaL_03.wav"), 1, 1.0, "main_pair", "Main Pair", "filename"),
            ClassifiedAudioFile(Path("DeccaC_03.wav"), 1, 1.0, "main_pair", "Main Pair", "filename"),
            ClassifiedAudioFile(Path("DeccaR_03.wav"), 1, 1.0, "main_pair", "Main Pair", "filename"),
        ],
    )

    assert [item.pan_position for item in plan.imports] == [-100, 0, 100]


def _template_index(*, with_guitar_slot: bool = True) -> dict:
    tracks = [
        _track("Drum_Bed", "TType_RoutingFolder", 2, "sp-music"),
        _track("KK_IN", "TType_Audio", 1, "sp-drum", parent="Drum_Bed"),
        _track("SN_TOP", "TType_Audio", 1, "sp-drum", parent="Drum_Bed"),
        _track("LV", "TType_RoutingFolder", 1, "sp-music"),
        _track("LV_Verse", "TType_Audio", 1, "sp-vocal", parent="LV"),
        _track("AGTA_Bus", "TType_Aux", 2, "sp-music"),
        _track("AGTA", "TType_BasicFolder", 0, None),
        _track("DB 1", "TType_Audio", 1, None, parent="Strings", ui_output="no output"),
    ]
    if with_guitar_slot:
        tracks.append(_track("AGTA 1", "TType_Audio", 2, "sp-music", parent="AGTA"))
    else:
        tracks.append(_track("AGTA_Main", "TType_Aux", 2, "sp-music", parent="AGTA_Bus"))
    return {
        "label": "test",
        "tracks": tracks,
        "ui_merge": {
            "ui_coverage_complete": True,
            "missing_ui_tracks": [],
            "closed_folders": [],
        },
    }


def _pop_index(
    *,
    with_piano_slot: bool = True,
    with_vocal_effect_returns: bool = False,
    with_rhythm_guitar_bus: bool = False,
) -> dict:
    tracks = [
        _track("Drum", "TType_RoutingFolder", 2, "sp-ins-input"),
        _track("KK_IN", "TType_Audio", 1, "sp-kk", parent="Drum"),
        _track("T1", "TType_Audio", 1, "sp-drum", parent="Drum"),
        _track("Bass", "TType_BasicFolder", 0, None),
        _track("Bass 1", "TType_Audio", 1, "sp-ins-input", parent="Bass"),
        _track("Piano", "TType_BasicFolder", 0, None),
        _track("AGTA", "TType_BasicFolder", 0, None),
        _track("EGTA", "TType_BasicFolder", 0, None),
        _track("EGTA_RythL", "TType_Audio", 1, "sp-ryth", parent="EGTA"),
        _track("EGTA_Solo", "TType_Audio", 1, "sp-ins-input", parent="EGTA"),
        _track("INS", "TType_Aux", 2, "sp-master"),
        _track("VOC", "TType_Aux", 2, "sp-master"),
    ]
    if with_vocal_effect_returns:
        tracks.extend(
            [
                _track("BV", "TType_RoutingFolder", 2, "sp-voc-input"),
                _track("BV 1", "TType_Audio", 2, "sp-bv-input", parent="BV"),
                _track("Vocal_Hall", "TType_Aux", 2, None),
            ]
        )
        tracks[-2]["contains_clips"] = True
    if with_rhythm_guitar_bus:
        tracks.extend(
            [
                _track("EGTA_RythR", "TType_Audio", 1, "sp-ryth", parent="EGTA"),
                _track("RythGTA_Bus", "TType_Aux", 2, "sp-ins-input", parent="EGTA"),
            ]
        )
    if with_piano_slot:
        tracks.append(_track("Piano 1", "TType_Audio", 2, "sp-ins-input", parent="Piano"))
    return {
        "label": "pop",
        "tracks": tracks,
    }


def _pop_review_index() -> dict:
    return {
        "label": "pop",
        "tracks": [
            _track("Drum", "TType_RoutingFolder", 2, "sp-ins"),
            _track("OH", "TType_Audio", 2, "sp-drum-general", parent="Drum"),
            _track("Room", "TType_Audio", 2, "sp-drum-general", parent="Drum"),
            _track("KK_IN", "TType_Audio", 1, "sp-kk", parent="Drum"),
            _track("KK_OUT", "TType_Audio", 1, "sp-kk", parent="Drum"),
            _track("KK_Bus", "TType_Aux", 1, "sp-drum-general", parent="Drum"),
            _track("Strings", "TType_RoutingFolder", 2, "sp-orch"),
            _track("First", "TType_RoutingFolder", 2, "sp-strings", parent="Strings"),
            _track("Main 1", "TType_Aux", 2, "sp-main-1", parent="First"),
            _track("V1 1", "TType_Audio", 1, "sp-main-1", parent="First"),
            _track("V2 1", "TType_Audio", 1, "sp-main-1", parent="First"),
            _track("VA 1", "TType_Audio", 1, "sp-main-1", parent="First"),
            _track("VC 1", "TType_Audio", 1, "sp-main-1", parent="First"),
            _track("Double", "TType_RoutingFolder", 2, "sp-strings", parent="Strings"),
            _track("Main 2", "TType_Aux", 2, "sp-main-2", parent="Double"),
            _track("V1 2", "TType_Audio", 1, "sp-main-2", parent="Double"),
            _track("V2 2", "TType_Audio", 1, "sp-main-2", parent="Double"),
            _track("VA 2", "TType_Audio", 1, "sp-main-2", parent="Double"),
            _track("VC 2", "TType_Audio", 1, "sp-main-2", parent="Double"),
            _track("Trible", "TType_RoutingFolder", 2, "sp-strings", parent="Strings"),
            _track("Main 3", "TType_Aux", 2, "sp-main-3", parent="Trible"),
            _track("V1 3", "TType_Audio", 1, "sp-main-3", parent="Trible"),
            _track("V2 3", "TType_Audio", 1, "sp-main-3", parent="Trible"),
            _track("VA 3", "TType_Audio", 1, "sp-main-3", parent="Trible"),
            _track("VC 3", "TType_Audio", 1, "sp-main-3", parent="Trible"),
            _track("Brass", "TType_RoutingFolder", 2, "sp-orch", parent="Strings"),
            _track("Prec", "TType_RoutingFolder", 2, "sp-orch", parent="Strings"),
            _track("INS", "TType_Aux", 2, "sp-master"),
        ],
    }


def _atmos_index() -> dict:
    return {
        "label": "atmos",
        "tracks": [
            _track("Drum_Bed", "TType_RoutingFolder", 10, "sp-bed", ui_output="Bed 1-10"),
            _track("Bass", "TType_BasicFolder", 0, None),
            _track("Bass 1", "TType_Audio", 1, "sp-bed", parent="Bass", ui_output="Bed 1-10"),
            _track("Piano_Bed", "TType_RoutingFolder", 10, "sp-bed", ui_output="Bed 1-10"),
            _track("民乐", "TType_BasicFolder", 0, None),
            _track("Reverb", "TType_BasicFolder", 0, None),
            _track("Vocal_Room", "TType_Aux", 2, "sp-bed", parent="Reverb", ui_output="Bed 1-10"),
        ],
    }


def _classical_index() -> dict:
    return {
        "label": "classical",
        "tracks": [
            _track("Strings", "TType_RoutingFolder", 2, "sp-master"),
            _track("ST_Frist", "TType_RoutingFolder", 2, "sp-strings", parent="Strings"),
            _track("V1 1", "TType_Audio", 1, "sp-st-frist", parent="ST_Frist"),
            _track("V2 1", "TType_Audio", 1, "sp-st-frist", parent="ST_Frist"),
            _track("DB 1", "TType_Audio", 1, "sp-st-frist", parent="ST_Frist"),
            _track("WW", "TType_RoutingFolder", 2, "sp-master"),
            _track("WW_Frist", "TType_RoutingFolder", 2, "sp-ww", parent="WW"),
            _track("WW_Main 1", "TType_Aux", 2, "sp-ww-first-input", parent="WW_Frist"),
            _track("WW_Double", "TType_RoutingFolder", 2, "sp-ww", parent="WW"),
            _track("WW_Main 2", "TType_Aux", 2, "sp-ww-double-input", parent="WW_Double"),
            _track("WW_Trible", "TType_RoutingFolder", 2, "sp-ww", parent="WW"),
            _track("WW_Main 3", "TType_Aux", 2, "sp-ww-trible-input", parent="WW_Trible"),
            _track("Brass", "TType_RoutingFolder", 2, "sp-master"),
            _track("BS_Frist", "TType_RoutingFolder", 2, "sp-bs", parent="Brass"),
            _track("BS_Main 1", "TType_Aux", 2, "sp-bs-first-input", parent="BS_Frist"),
            _track("BS_Double", "TType_RoutingFolder", 2, "sp-bs", parent="Brass"),
            _track("BS_Main 2", "TType_Aux", 2, "sp-bs-double-input", parent="BS_Double"),
            _track("BS_Trible", "TType_RoutingFolder", 2, "sp-bs", parent="Brass"),
            _track("BS_Main 3", "TType_Aux", 2, "sp-bs-trible-input", parent="BS_Trible"),
            _track("Piano", "TType_RoutingFolder", 2, "sp-master"),
            _track("Piano_Main", "TType_Aux", 2, "sp-piano-input", parent="Piano"),
        ],
    }


def _track(
    name: str,
    track_type: str,
    channel_count: int,
    signalpath_id: str | None,
    *,
    parent: str | None = None,
    ui_input: str | None = None,
    ui_output: str | None = None,
) -> dict:
    return {
        "name": name,
        "type": track_type,
        "format": "TFormat_Mono" if channel_count == 1 else "TFormat_Stereo",
        "channel_count": channel_count,
        "contains_clips": False,
        "parent_folder_name": parent,
        "main_output_signalpath_id": signalpath_id,
        "ui_main_input": ui_input or name if track_type == "TType_Aux" else ui_input,
        "ui_main_output": ui_output,
    }
