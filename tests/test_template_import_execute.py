from __future__ import annotations

from typing import Any

import mixprep.template_import_execute as execute
from mixprep.pt_sdk import PtCommandError
from mixprep.template_import_execute import (
    apply_create_tracks_from_import_plan,
    template_import_apply_result_to_dict,
)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, method: str, body: dict[str, Any] | None = None, **_: Any) -> Any:
        self.calls.append((method, body or {}))
        if method == "CId_GetTrackList":
            return {"track_list": [{"id": "ref-1", "name": "WW_Frist"}]}
        if method == "CId_GetTrackMainOutputAssignments":
            return {"signalpath_ids": ["sp-ww"]}
        if method == "CId_CreateNewTracks":
            return {"created_track_ids": ["new-1"]}
        return {}


def test_apply_create_tracks_from_import_plan_creates_and_routes_only_new_tracks() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {"action": "use_existing_track", "target_track_name": "V1 1"},
                {
                    "action": "create_audio_track",
                    "source_path": "Fl1_01.wav",
                    "create_track_name": "MP_woodwinds_Fl1_01",
                    "create_track_format": "TFormat_Mono",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "child_main_receiver_output",
                    "route_reference_track_name": "WW_Frist",
                },
            ]
        },
    )

    assert result.skipped_existing_count == 1
    assert len(result.import_tracks) == 1
    assert result.import_tracks[0].name == "MP_woodwinds_Fl1_01"
    assert result.skipped_unroutable_count == 0
    assert result.created_tracks[0].track_id == "new-1"
    assert result.created_tracks[0].signalpath_id == "sp-ww"
    assert client.calls == [
        (
            "CId_GetTrackList",
            {
                "track_filter_list": [{"filter": "TLFilter_All", "is_inverted": False}],
                "is_filter_list_additive": True,
                "pagination_request": {"limit": 0, "offset": 0},
            },
        ),
        ("CId_GetTrackMainOutputAssignments", {"track_ids": ["ref-1"]}),
        (
            "CId_CreateNewTracks",
            {
                "number_of_tracks": 1,
                "track_name": "MP_woodwinds_Fl1_01",
                "track_format": "TFormat_Mono",
                "track_type": "TType_Audio",
                "track_timebase": "TTimebase_Samples",
                "insertion_point_position": "TIPoint_Last",
            },
        ),
        ("CId_SetTrackMainOutputAssignments", {"track_ids": ["new-1"], "signalpath_ids": ["sp-ww"]}),
        ("CId_SetTrackColor", {"track_ids": ["new-1"], "color_index": 1}),
    ]


def test_apply_create_tracks_sets_created_track_pan_when_planned() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "Pad_L.wav",
                    "create_track_name": "Pad_L",
                    "create_track_format": "TFormat_Mono",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "child_main_receiver_output",
                    "route_reference_track_name": "WW_Frist",
                    "pan_position": -100,
                    "pan_rule": "filename_position",
                },
            ]
        },
    )

    assert result.created_tracks[0].pan_position == -100
    assert result.created_tracks[0].pan_rule == "filename_position"
    assert result.pan_warning_count == 0
    assert result.pan_warnings == ()


def test_apply_create_tracks_defers_ui_output_bus_routes() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "DeccaL.wav",
                    "create_track_name": "MainDeccaL",
                    "create_track_format": "TFormat_Mono",
                    "route_signalpath_id": None,
                    "route_signalpath_source": "ui_main_aux_input_bus",
                    "route_reference_track_name": "Main 1",
                    "detected_role": "main_pair",
                },
            ]
        },
    )

    assert result.skipped_unroutable_count == 0
    assert result.created_tracks[0].route_signalpath_source == "ui_main_aux_input_bus"
    assert result.created_tracks[0].route_reference_track_name == "Main 1"
    assert all(call[0] != "CId_SetTrackMainOutputAssignments" for call in client.calls)


def test_apply_create_tracks_defers_generic_ui_named_output_bus_routes() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "FX_01.wav",
                    "create_track_name": "FX_01",
                    "create_track_format": "TFormat_Stereo",
                    "route_signalpath_id": None,
                    "route_signalpath_source": "ui_named_output_bus",
                    "route_reference_track_name": "FX",
                    "detected_role": "synth_fx",
                },
            ]
        },
    )

    assert result.skipped_unroutable_count == 0
    assert result.created_tracks[0].route_signalpath_source == "ui_named_output_bus"
    assert result.created_tracks[0].route_reference_track_name == "FX"
    assert all(call[0] != "CId_SetTrackMainOutputAssignments" for call in client.calls)


def test_apply_create_tracks_moves_generated_routing_folder_with_creation_name(monkeypatch: Any) -> None:
    class GeneratedRoutingFolderClient(FakeClient):
        def __init__(self) -> None:
            super().__init__()
            self.created_tracks: list[dict[str, str]] = []
            self.folder_created = False
            self.folder_name = ""
            self.create_index = 0

        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                tracks = [{"id": "ref-1", "name": "INS", "type": "TType_Aux"}]
                if self.folder_created:
                    tracks.append({"id": "folder-1", "name": self.folder_name, "type": "TType_RoutingFolder"})
                    tracks.extend(
                        {
                            "id": item["id"],
                            "name": item["name"],
                            "type": "TType_Audio",
                            "parent_folder_name": self.folder_name,
                        }
                        for item in self.created_tracks
                    )
                else:
                    tracks.extend(
                        {"id": item["id"], "name": item["name"], "type": "TType_Audio"}
                        for item in self.created_tracks
                    )
                return {"track_list": tracks}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-ww"]}
            if method == "CId_CreateNewTracks":
                self.create_index += 1
                track_id = f"new-{self.create_index}"
                self.created_tracks.append({"id": track_id, "name": (body or {})["track_name"]})
                return {"created_track_ids": [track_id]}
            if method in {"CId_SelectTracksByName", "CId_SetTrackMainOutputAssignments"}:
                return {}
            return {}

    client = GeneratedRoutingFolderClient()

    def fake_move(*, folder_type: str = "basic", route_tracks: bool = False, folder_name: str | None = None) -> None:
        assert folder_type == "routing"
        assert route_tracks is True
        assert folder_name == "民乐"
        client.folder_created = True
        client.folder_name = folder_name or ""

    monkeypatch.setattr(execute, "_click_move_selected_tracks_to_new_folder", fake_move)

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "Dizi.wav",
                    "create_track_name": "Dizi",
                    "create_track_format": "TFormat_Mono",
                    "target_folder_name": "民乐",
                    "target_folder_action": "create_routing_folder",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "global_instrumental_stem",
                    "route_reference_track_name": "民乐",
                    "detected_role": "chinese_folk",
                }
            ]
        },
    )

    assert result.created_folders[0].folder_name == "民乐"
    assert (
        "CId_SelectTracksByName",
        {"track_names": ["Dizi"], "selection_mode": "SMode_Replace"},
    ) in client.calls
    assert ("CId_SetTrackMainOutputAssignments", {"track_ids": ["folder-1"], "signalpath_ids": ["sp-ww"]}) in client.calls
    assert all(body.get("track_type") != "TType_RoutingFolder" for method, body in client.calls if method == "CId_CreateNewTracks")


def test_apply_create_tracks_sets_created_track_color_from_role() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "Bass01",
                    "detected_role": "bass",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "global_instrumental_stem",
                }
            ]
        },
    )

    assert result.created_tracks[0].color_index == 9
    assert result.color_warning_count == 0
    assert ("CId_SetTrackColor", {"track_ids": ["new-1"], "color_index": 9}) in client.calls


def test_apply_create_tracks_inserts_created_tracks_after_target_folder_and_prior_sibling() -> None:
    class IncrementingClient(FakeClient):
        def __init__(self) -> None:
            super().__init__()
            self.index = 0

        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                return {"track_list": [{"id": "ref-1", "name": "INS"}]}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-ins"]}
            if method == "CId_CreateNewTracks":
                self.index += 1
                return {"created_track_ids": [f"new-{self.index}"]}
            return {}

    client = IncrementingClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "PercTimp101",
                    "route_signalpath_id": "sp-ins",
                    "route_signalpath_source": "global_instrumental_stem",
                    "route_reference_track_name": "INS",
                    "target_folder_name": "Prec",
                    "create_after_track_name": "Prec",
                },
                {
                    "action": "create_audio_track",
                    "create_track_name": "PercLoop01",
                    "route_signalpath_id": "sp-ins",
                    "route_signalpath_source": "global_instrumental_stem",
                    "route_reference_track_name": "INS",
                    "target_folder_name": "Prec",
                    "create_after_track_name": "Prec",
                },
            ]
        },
    )

    create_calls = [body for method, body in client.calls if method == "CId_CreateNewTracks"]
    assert result.skipped_unroutable_count == 0
    assert [item.track_id for item in result.created_tracks] == ["new-1", "new-2"]
    assert create_calls[0]["insertion_point_position"] == "TIPoint_After"
    assert create_calls[0]["insertion_point_track_name"] == "Prec"
    assert create_calls[1]["insertion_point_position"] == "TIPoint_After"
    assert create_calls[1]["insertion_point_track_name"] == "PercTimp101"
    assert ("CId_SetTrackOpenState", {"track_names": ["Prec"], "enabled": True}) in client.calls


def test_apply_create_tracks_can_resolve_existing_import_targets() -> None:
    class ExistingClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                return {"track_list": [{"id": "ref-1", "name": "KK_IN"}, {"id": "ref-2", "name": "INS"}]}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-kk", "sp-ins"]}
            return {}

    result = apply_create_tracks_from_import_plan(
        ExistingClient(),
        {
            "imports": [
                {
                    "action": "use_existing_track",
                    "source_path": "Kick.wav",
                    "detected_role": "drums",
                    "target_track_name": "KK_IN",
                    "parent_folder_name": "Drum",
                    "route_signalpath_id": "sp-kk",
                }
            ]
        },
        include_existing_import_targets=True,
    )

    assert result.skipped_existing_count == 0
    assert result.skipped_missing_existing_count == 0
    assert len(result.import_tracks) == 1
    assert result.import_tracks[0].id == "ref-1"
    assert result.import_tracks[0].name == "KK_IN"
    assert result.import_tracks[0].source_path.name == "Kick.wav"


def test_apply_create_tracks_skips_unroutable_create_items() -> None:
    result = apply_create_tracks_from_import_plan(
        FakeClient(),
        {"imports": [{"action": "create_audio_track", "create_track_name": "MP_audio"}]},
    )

    assert result.created_tracks == ()
    assert result.skipped_unroutable_count == 1


def test_apply_create_tracks_skips_stale_signalpath_before_creating() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "MP_audio",
                    "route_signalpath_id": "stale-sp",
                }
            ]
        },
    )

    assert result.created_tracks == ()
    assert result.skipped_unroutable_count == 1
    assert not any(call[0] == "CId_CreateNewTracks" for call in client.calls)


def test_apply_create_tracks_falls_back_when_bulk_output_query_hits_unsupported_track() -> None:
    class MixedOutputClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                return {
                    "track_list": [
                        {"id": "ref-ok", "name": "INS", "type": "TType_Aux"},
                        {"id": "ref-master", "name": "Mastering", "type": "TType_Master"},
                    ]
                }
            if method == "CId_GetTrackMainOutputAssignments":
                track_ids = (body or {}).get("track_ids", [])
                if track_ids == ["ref-ok", "ref-master"] or track_ids == ["ref-master"]:
                    raise PtCommandError("Unsupported track (no output section)")
                return {"signalpath_ids": ["sp-ins"]}
            if method == "CId_CreateNewTracks":
                return {"created_track_ids": ["new-1"]}
            return {}

    client = MixedOutputClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "Piano.wav",
                    "create_track_name": "Piano",
                    "route_signalpath_id": "sp-ins",
                    "route_signalpath_source": "global_classical_music_stem",
                }
            ]
        },
    )

    assert result.skipped_unroutable_count == 0
    assert result.created_tracks[0].track_name == "Piano"
    assert ("CId_GetTrackMainOutputAssignments", {"track_ids": ["ref-ok"]}) in client.calls
    assert ("CId_GetTrackMainOutputAssignments", {"track_ids": ["ref-master"]}) in client.calls


def test_apply_create_tracks_resolves_stale_child_audio_route_from_current_folder_children() -> None:
    class StaleChildRouteClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                return {
                    "track_list": [
                        {"id": "folder-1", "name": "ST_Frist", "type": "TType_RoutingFolder"},
                        {"id": "audio-1", "name": "V1 1", "type": "TType_Audio", "parent_folder_name": "ST_Frist"},
                    ]
                }
            if method == "CId_GetTrackMainOutputAssignments":
                track_ids = (body or {}).get("track_ids", [])
                if track_ids == ["folder-1", "audio-1"]:
                    return {"signalpath_ids": ["current-folder-out", "current-child-out"]}
                if track_ids == ["folder-1"]:
                    return {"signalpath_ids": ["current-folder-out"]}
                if track_ids == ["audio-1"]:
                    return {"signalpath_ids": ["current-child-out"]}
            if method == "CId_CreateNewTracks":
                return {"created_track_ids": ["new-1"]}
            return {}

    client = StaleChildRouteClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "Violin_Extra",
                    "route_signalpath_id": "stale-child-out",
                    "route_signalpath_source": "child_audio_outputs",
                    "route_reference_track_name": "ST_Frist",
                }
            ]
        },
    )

    assert result.skipped_unroutable_count == 0
    assert result.created_tracks[0].signalpath_id == "current-child-out"
    assert ("CId_SetTrackMainOutputAssignments", {"track_ids": ["new-1"], "signalpath_ids": ["current-child-out"]}) in client.calls


def test_apply_create_tracks_resolves_stale_classical_global_route_from_current_structure() -> None:
    class StaleGlobalRouteClient(FakeClient):
        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                return {
                    "track_list": [
                        {"id": "strings", "name": "Strings", "type": "TType_RoutingFolder"},
                        {"id": "ww", "name": "WW", "type": "TType_RoutingFolder"},
                        {"id": "brass", "name": "Brass", "type": "TType_RoutingFolder"},
                        {"id": "master", "name": "Mastering", "type": "TType_Aux"},
                    ]
                }
            if method == "CId_GetTrackMainOutputAssignments":
                track_ids = (body or {}).get("track_ids", [])
                if len(track_ids) > 1:
                    return {"signalpath_ids": ["current-music-stem", "current-music-stem", "current-music-stem", "master-out"]}
                if track_ids in (["strings"], ["ww"], ["brass"]):
                    return {"signalpath_ids": ["current-music-stem"]}
                if track_ids == ["master"]:
                    return {"signalpath_ids": ["master-out"]}
            if method == "CId_CreateNewTracks":
                return {"created_track_ids": ["new-1"]}
            return {}

    client = StaleGlobalRouteClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "Piano_Spot",
                    "route_signalpath_id": "stale-global-route",
                    "route_signalpath_source": "global_classical_music_stem",
                    "route_reference_track_name": "Mastering",
                }
            ]
        },
    )

    assert result.skipped_unroutable_count == 0
    assert result.created_tracks[0].signalpath_id == "current-music-stem"
    assert ("CId_SetTrackMainOutputAssignments", {"track_ids": ["new-1"], "signalpath_ids": ["current-music-stem"]}) in client.calls


def test_apply_create_tracks_skips_unsafe_receiver_main_output_routes() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "Piano_L",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "receiver_main_output",
                }
            ]
        },
    )

    assert result.created_tracks == ()
    assert result.skipped_unroutable_count == 1
    assert not any(call[0] == "CId_CreateNewTracks" for call in client.calls)


def test_apply_create_tracks_skips_legacy_plans_without_route_source() -> None:
    client = FakeClient()

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "create_track_name": "Legacy",
                    "route_signalpath_id": "sp-ww",
                }
            ]
        },
    )

    assert result.created_tracks == ()
    assert result.skipped_unroutable_count == 1
    assert not any(call[0] == "CId_CreateNewTracks" for call in client.calls)


def test_apply_create_tracks_creates_missing_basic_folder_once(monkeypatch: Any) -> None:
    class FolderWrapClient(FakeClient):
        def __init__(self) -> None:
            super().__init__()
            self.created_tracks: list[dict[str, str]] = []
            self.folder_created = False
            self.create_index = 0

        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                tracks = [{"id": "ref-1", "name": "INS", "type": "TType_Aux"}]
                if self.folder_created:
                    tracks.append({"id": "folder-1", "name": "民乐", "type": "TType_BasicFolder"})
                    tracks.extend(
                        {
                            "id": item["id"],
                            "name": item["name"],
                            "type": "TType_Audio",
                            "parent_folder_name": "民乐",
                        }
                        for item in self.created_tracks
                    )
                else:
                    tracks.extend(
                        {"id": item["id"], "name": item["name"], "type": "TType_Audio"}
                        for item in self.created_tracks
                    )
                return {"track_list": tracks}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-ww"]}
            if method == "CId_CreateNewTracks":
                self.create_index += 1
                track_id = f"new-{self.create_index}"
                self.created_tracks.append({"id": track_id, "name": (body or {})["track_name"]})
                return {"created_track_ids": [track_id]}
            if method in {"CId_SelectTracksByName", "CId_RenameTargetTrack"}:
                return {}
            return {}

    client = FolderWrapClient()

    def fake_move(*, folder_type: str = "basic", route_tracks: bool = False, folder_name: str | None = None) -> None:
        assert folder_type == "basic"
        assert route_tracks is False
        assert folder_name == "民乐"
        client.folder_created = True

    monkeypatch.setattr(execute, "_click_move_selected_tracks_to_new_folder", fake_move)

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "Dizi_01.wav",
                    "create_track_name": "Dizi_01",
                    "create_track_format": "TFormat_Mono",
                    "target_folder_name": "民乐",
                    "target_folder_action": "create_basic_folder",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "global_instrumental_stem",
                },
                {
                    "action": "create_audio_track",
                    "source_path": "Xiao_01.wav",
                    "create_track_name": "Xiao_01",
                    "create_track_format": "TFormat_Mono",
                    "target_folder_name": "民乐",
                    "target_folder_action": "create_basic_folder",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "global_instrumental_stem",
                },
            ]
        },
    )

    folder_creates = [
        body
        for method, body in client.calls
        if method == "CId_CreateNewTracks" and body.get("track_type") == "TType_BasicFolder"
    ]
    audio_creates = [
        body
        for method, body in client.calls
        if method == "CId_CreateNewTracks" and body.get("track_type") == "TType_Audio"
    ]

    assert len(result.created_folders) == 1
    assert result.created_folders[0].folder_name == "民乐"
    assert folder_creates == []
    assert [body["track_name"] for body in audio_creates] == ["Dizi_01", "Xiao_01"]
    assert (
        "CId_SelectTracksByName",
        {"track_names": ["Dizi_01", "Xiao_01"], "selection_mode": "SMode_Replace"},
    ) in client.calls
    assert all(method != "CId_RenameTargetTrack" for method, _body in client.calls)


def test_apply_create_tracks_falls_back_to_direct_basic_folder_create(monkeypatch: Any) -> None:
    class FolderFallbackClient(FakeClient):
        def __init__(self) -> None:
            super().__init__()
            self.created_tracks: list[dict[str, str]] = []
            self.created_folder = False
            self.create_index = 0

        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                tracks = [
                    {"id": item["id"], "name": item["name"], "type": "TType_Audio"}
                    for item in self.created_tracks
                ]
                if self.created_folder:
                    tracks.append({"id": "folder-1", "name": "Vocals", "type": "TType_BasicFolder"})
                return {"track_list": tracks}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": []}
            if method == "CId_CreateNewTracks":
                if (body or {}).get("track_type") == "TType_BasicFolder":
                    self.created_folder = True
                    return {"created_track_ids": ["folder-1"]}
                self.create_index += 1
                track_id = f"new-{self.create_index}"
                self.created_tracks.append({"id": track_id, "name": (body or {})["track_name"]})
                return {"created_track_ids": [track_id]}
            if method == "CId_SelectTracksByName":
                return {}
            return {}

    client = FolderFallbackClient()
    monkeypatch.setattr(execute, "_click_move_selected_tracks_to_new_folder", lambda **kwargs: None)

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "voc.wav",
                    "create_track_name": "vocals_voc",
                    "create_track_format": "TFormat_Mono",
                    "target_folder_name": "Vocals",
                    "target_folder_action": "create_basic_folder",
                    "route_signalpath_source": "session_default_output",
                },
            ]
        },
    )

    assert len(result.created_folders) == 1
    assert result.created_folders[0].folder_name == "Vocals"


def test_apply_create_tracks_creates_missing_routing_folder_with_route_tracks(monkeypatch: Any) -> None:
    class RoutingFolderWrapClient(FakeClient):
        def __init__(self) -> None:
            super().__init__()
            self.created_tracks: list[dict[str, str]] = []
            self.folder_created = False
            self.create_index = 0

        def call(self, method: str, body: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            self.calls.append((method, body or {}))
            if method == "CId_GetTrackList":
                tracks = [{"id": "ref-1", "name": "Output", "type": "TType_Aux"}]
                if self.folder_created:
                    tracks.append({"id": "folder-1", "name": "FX", "type": "TType_RoutingFolder"})
                    tracks.extend(
                        {
                            "id": item["id"],
                            "name": item["name"],
                            "type": "TType_Audio",
                            "parent_folder_name": "FX",
                        }
                        for item in self.created_tracks
                    )
                else:
                    tracks.extend(
                        {"id": item["id"], "name": item["name"], "type": "TType_Audio"}
                        for item in self.created_tracks
                    )
                return {"track_list": tracks}
            if method == "CId_GetTrackMainOutputAssignments":
                return {"signalpath_ids": ["sp-output"]}
            if method == "CId_CreateNewTracks":
                self.create_index += 1
                track_id = f"new-{self.create_index}"
                self.created_tracks.append({"id": track_id, "name": (body or {})["track_name"]})
                return {"created_track_ids": [track_id]}
            if method in {"CId_SelectTracksByName", "CId_RenameTargetTrack"}:
                return {}
            return {}

    client = RoutingFolderWrapClient()

    def fake_move(*, folder_type: str = "basic", route_tracks: bool = False, folder_name: str | None = None) -> None:
        assert folder_type == "routing"
        assert route_tracks is True
        assert folder_name == "FX"
        client.folder_created = True

    monkeypatch.setattr(execute, "_click_move_selected_tracks_to_new_folder", fake_move)

    result = apply_create_tracks_from_import_plan(
        client,
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "FX_01.wav",
                    "create_track_name": "FX_01",
                    "create_track_format": "TFormat_Mono",
                    "target_folder_name": "FX",
                    "target_folder_action": "create_routing_folder",
                    "route_signalpath_source": "session_default_output",
                },
                {
                    "action": "create_audio_track",
                    "source_path": "FX_02.wav",
                    "create_track_name": "FX_02",
                    "create_track_format": "TFormat_Mono",
                    "target_folder_name": "FX",
                    "target_folder_action": "create_routing_folder",
                    "route_signalpath_source": "session_default_output",
                },
            ]
        },
    )

    folder_creates = [
        body
        for method, body in client.calls
        if method == "CId_CreateNewTracks" and body.get("track_type") == "TType_RoutingFolder"
    ]

    assert len(result.created_folders) == 1
    assert result.created_folders[0].folder_name == "FX"
    assert folder_creates == []
    assert (
        "CId_SelectTracksByName",
        {"track_names": ["FX_01", "FX_02"], "selection_mode": "SMode_Replace"},
    ) in client.calls
    assert all(method != "CId_RenameTargetTrack" for method, _body in client.calls)


def test_template_import_apply_result_to_dict_serializes_summary() -> None:
    result = apply_create_tracks_from_import_plan(
        FakeClient(),
        {
            "imports": [
                {
                    "action": "create_audio_track",
                    "source_path": "Fl1_01.wav",
                    "create_track_name": "MP_woodwinds_Fl1_01",
                    "route_signalpath_id": "sp-ww",
                    "route_signalpath_source": "child_main_receiver_output",
                }
            ]
        },
    )

    data = template_import_apply_result_to_dict(result)

    assert data["summary"]["created_track_count"] == 1
    assert data["summary"]["created_folder_count"] == 0
    assert data["summary"]["import_target_count"] == 1
    assert data["created_tracks"][0]["track_name"] == "MP_woodwinds_Fl1_01"
    assert data["import_targets"][0]["track_name"] == "MP_woodwinds_Fl1_01"
