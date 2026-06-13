# MixPrep Development Plan

## Scope

MixPrep 的近期目标改为：在导入音频前让用户选择混音预设，用内置 `.ptx` 模板创建或打开 Pro Tools session，在模板已有 Bus 和 RoutingFolder 结构上创建导入轨、设置输出、导入音频素材，并在导入后执行 Strip Silence 类清理。

这不是只读模板分析工具。三份模板分析文档仍然是事实来源，但 Stage 0 已确认 `CId_CreateSignalPath` 不能创建 Bus，因此 MixPrep v1 不再尝试“凭空生成模板”。模板结构必须来自随应用分发或用户配置的 `.ptx` 文件。

| 预设 | 目标 | 路由核心 |
| --- | --- | --- |
| `pop` / 流行立体声混音 | 从 `流行立体声混音模板.ptx` 派生 session，按流行模板组织导入素材 | 新导入轨 -> 模板已有分组/局部 bus -> `INS` 或 `VOC` -> `Mastering` -> Main Output |
| `classical` / 古典立体声混音 | 从 `古典立体声混音模板.ptx` 派生 session，按古典模板组织管弦乐素材 | 新导入轨 -> 模板已有 pass/family bus -> `Mastering` |
| `atmos` / 全景声混音 | 从 `杜比全景声混音模板.ptx` 派生 session，使用模板已有 7.1.2 Bed 体系 | 新导入轨 -> 模板已有 `_Bed` routing folders / Atmos returns -> renderer-facing bed path |

导入后默认清理策略：

- 阈值：低于 `-60 dB` 的静音段切除。
- 边界：每个保留音频块前后各 `10 ms` 淡入淡出。
- 最小音频块长度：`500 ms`。

## Template Facts To Preserve

### Template Files

MixPrep v1 内置三个模板预设，默认从 repo/app 的 `templates/` 目录解析实际 `.ptx` 文件名。文件名可在 `presets/session_templates.yaml` 中改写，以便 studio 使用自己的模板副本。

| Preset key | Default template file | Primary open mode |
| --- | --- | --- |
| `pop` | `流行立体声混音模板.ptx` | `CId_CreateSession` with `create_from_template` |
| `classical` | `古典立体声混音模板.ptx` | `CId_CreateSession` with `create_from_template` |
| `atmos` | `杜比全景声混音模板.ptx` | `CId_CreateSession` with `create_from_template` |

Fallback mode is `CId_OpenSession` against the configured template path when Pro Tools cannot create from a template group/name. Opening the template directly is useful for inspection and Stage probes, but normal user imports should create a new session from the template to avoid mutating the source `.ptx`.

### Template Indexing Notes

- PTSL reliably reads track name, track type, track format/channel count, parent folder, and main output `signalpath_id` via `CId_GetTrackList` and `CId_GetTrackMainOutputAssignments`.
- The current generated PTSL proto does not expose a direct command for reading track main input assignments.
- TODO: add an optional Pro Tools UI scraper for template inspection that reads visible Audio IO selectors (`inpt` / `opna`) and merges those values into the template index as UI-sourced fields. Mark UI-sourced values separately from PTSL-sourced values.
- Atmos UI inspection has confirmed that the Edit window can expose an `OBJECT` column. Treat that column as the current source of truth for object assignment state until a PTSL object-assignment command is found. A visible first capture is stored in `testing/atmos_ui_object_capture_visible.json`.
- UI merge support now exists in `mixprep.template_index` and the CLI command `mixprep preset merge-ui INDEX UI_CAPTURE --output OUTPUT`. It preserves PTSL fields, adds `ui_*` fields, classifies `Bed + no object` rows as `renderer_bed_route`, and skips observations marked `not_template_evidence`. The current Atmos merged artifact is `testing/template_index_atmos_ui_merged.json`.
- Keep the first automation path based on PTSL output `signalpath_id` because it is stable for routing newly created tracks. Use UI input names mainly to document receiver tracks such as `Main`, `Amb`, `Prec`, `Piano`, `INS`, `VOC`, and `Mastering`.

### Pop Preset

流行模板是完整 stereo pop mix 结构，已确认 90 轨和 15 个主输出路径。MixPrep 的 `pop` 预设应保留这些关键语义：

- Top-level import areas: `Drum`, `Bass`, `Piano`, `Orch`, `AGTA`, `EGTA`, `PAD`, `FX`, `R&H`, `Other`, `BV`, `LV`。
- `TType_BasicFolder` 只做组织，例如 `Bass`、`Piano`、`AGTA`、`EGTA`、`Reverb`、`Delay`。
- `Drum` 是 stereo RoutingFolder，内部含 `KK_Bus`、`SN_Bus`、`OH`、`Room`、toms、hat/ride、drum returns。
- `Orch` 下保留 `Strings -> First/Double/Trible` 的 pass 层级，`Brass`、`WW`、`Prec` 是 routed reserve destinations。
- `BV` 是 stereo RoutingFolder，但已测输出进 `INS`。
- `LV` 是 mono RoutingFolder，`LV_Verse` 和 `LV_Chorus` 是主唱段落拆分，不是 double layer。
- 高层流向为 `section buses -> INS/VOC -> Mastering -> Main Output`。

### Classical Preset

古典模板是 orchestral family/pass 结构，已确认 44 轨和 14 个主输出路径。MixPrep 的 `classical` 预设应保留这些关键语义：

- Top-level families: `Strings`, `WW`, `Brass`, `Prec`, `Piano`, plus organization folders `Other`, `Reverb`。
- `Strings` 下有 `ST_Frist`、`ST_Double`、`ST_Trible`，原始拼写必须保留。
- String pass 导入目标为 `V1`、`V2`、`VA`、`VC`、`DB`，每个 pass 另有 `ST_Main 1/2/3` stereo aux。
- `WW` 和 `Brass` 有 pass routing folders 和 main aux placeholders，但当前没有 mono section audio tracks。
- `Prec` 和 `Piano` 是已路由的 future import destinations。
- `Reverb_ER`、`Reverb_Tail` 是全局 orchestral ambience returns，直接进 `Mastering`。
- 高层流向为 `family source -> pass routing folder -> family routing folder -> Mastering -> Main Output`。

### Atmos Preset

Atmos 模板是 pop vocabulary 改造成 7.1.2 Bed 的结构，已确认 91 轨、16 个 `TFormat_7_1_2` Bed/return 相关轨道和 15 个主输出分组。MixPrep 的 `atmos` 预设应保留这些关键语义：

- 没有可见 `Mastering` 或 `Master 1`；最终流向 renderer-facing bed path / Dolby Atmos Renderer。
- Bed parents: `Drum_Bed`, `Orch_Bed`, `Piano_Bed`, `PAD_Bed`, `BV_Bed`。
- Orchestra bed: `Strings_Bed`, `Brass_Bed`, `WW_Bed`, `Prec_Bed -> Orch_Bed`。
- Strings bed pass: `First_Bed`, `Double_Bed`, `Trible_Bed -> Strings_Bed`。
- `Main 1/2/3` 是 LCR，不是 master tracks。
- Atmos returns: `Drum_AtmosRoom`, `Piano_AtmosReverb`, `Strings_AtmosReverb`, `LV_AtmosReverb` are `TFormat_7_1_2` aux returns。
- `LV` 仍是 mono RoutingFolder，但其 Atmos reverb return 是 7.1.2。
- Object routing 当前未被 PTSL/ESI 数据直接确认；UI 已确认 Atmos 模板可见 `OBJECT` 列，当前可见页多条 return/delay 轨显示 `no object`。预设第一版只做 Bed，不创建 Renderer Object 路由，除非后续完整 UI 抓取或 PTSL 实测证明对象分配可控。

## PTSL Command Surface

当前本地 `src/mixprep/ptsl_gen/PTSL_pb2.py` 描述符确认了以下可用命令和字段。开发时必须先用小 session 实测每个 mutating command 的实际 Pro Tools 行为。

### Connection And Inspection

| Command | Use |
| --- | --- |
| `CId_RegisterConnection` | 注册 PTSL client 并取得 `session_id` |
| `CId_HostReadyCheck` | 确认 Pro Tools 可响应 |
| `CId_GetPTSLVersion` | 读取版本，决定 request header version |
| `CId_GetTrackList` | 建轨/导入/路由后重新读取轨道 ID |
| `CId_GetTrackMainOutputAssignments` | 验证主输出是否正确 |
| `CId_GetRendererOutSignalPath` | Atmos session 中验证 renderer-facing path |

### Import

`CId_Import` / `ImportRequestBody`:

- `import_type`: 使用 `IType_Audio`。
- `audio_data.file_list`: 待导入音频路径。
- `audio_data.audio_operations`: `AOperations_AddAudio` / `CopyAudio` / `ConvertAudio` / `Default`，第一版优先 `CopyAudio` 或 `Default`。
- `audio_data.destination`: `MDestination_NewTrack` 或 `MDestination_ClipList`。
- `audio_data.location`: `MLocation_SessionStart` / `SongStart` / `Selection` / `Spot`。
- `audio_data.location_data`: spot 导入时使用 `SpotLocationData`。

`CId_ImportAudioToClipList` / `CId_SpotClipsByID` 是备选路径：先导入到 Clip List，再按分类 spot 到已创建目标轨。这个路径更适合“先按预设建轨，再把素材放到指定轨”的实现，但需要实测 `file_id` / `clip_id` 到 `dst_track_id` 的稳定性。

### Track Creation

`CId_CreateNewTracks` / `CreateNewTracksRequestBody`:

- `number_of_tracks`
- `track_name`
- `track_format`: `TFormat_Mono`, `TFormat_Stereo`, `TFormat_LCR`, `TFormat_7_1_2`, `TFormat_None`
- `track_type`: `TType_Audio`, `TType_Aux`, `TType_BasicFolder`, `TType_RoutingFolder`, `TType_Master`
- `track_timebase`: first version uses `TTimebase_Samples`
- `insertion_point_position`: `TIPoint_First`, `Last`, `Before`, `After`
- `insertion_point_track_name`

Important risk: PTSL 建 routing folder 后是否能通过 API 设置 folder membership 还未在当前 proto 中明确看到。第一版计划应优先验证：

1. `CreateNewTracks` 是否支持创建 folder track。
2. `insertion_point_*` 能否稳定控制顺序。
3. 创建在 folder 附近的 tracks 是否自动进入 folder；如果不能，第一版只保证路由正确，UI folder nesting 降级为命名和顺序组织。

### Signal Paths And Routing

Stage 0 finding: `CId_CreateSignalPath` exists in the generated proto, but local mutating probes show it does not support creating Bus paths in the target Pro Tools/PTSL environment. Treat this as an API limitation for v1. MixPrep must not depend on creating missing Bus paths during normal imports.

`CId_SetTrackMainOutputAssignments` / `SetTrackMainOutputAssignmentsRequestBody`:

- `track_ids`
- `track_names`
- `signalpath_ids`

Implementation rule:

- Load or create the session from a `.ptx` template that already contains the required Bus and Renderer Bed paths.
- Re-read `GetTrackList` and `GetTrackMainOutputAssignments` immediately after opening/creating the session to build a template routing index.
- Resolve destination `signalpath_id` values from existing template tracks with known outputs, not from newly created signal paths.
- Create only import audio tracks and optional RoutingFolder tracks that Stage 0 has verified `CreateNewTracks` can create.
- Assign main outputs by `track_ids` where possible; names are fallback.
- Verify with `GetTrackMainOutputAssignments`.
- If a required Bus cannot be found in the template routing index, fail before import with a template validation error.

### Strip Silence And Fades

Current proto does not expose an obvious `StripSilence` command. Related available commands:

- `CId_SelectAllClipsOnTrack`
- `CId_ExtendSelectionToTargetTracks`
- `CId_SetTimelineSelection`
- `CId_GetEditSelection`
- `CId_TrimToSelection`
- `CId_CreateFadesBasedOnPreset`
- `CId_GetClipList`
- `CId_CreateAudioClips`
- `CId_SpotClipsByID`
- `CId_ConsolidateClip`

First implementation must be split into two tracks:

1. PTSL-native probe: verify whether current Pro Tools PTSL version has hidden/menu-equivalent Strip Silence support outside this generated proto. If not, mark direct Strip Silence as unavailable.
2. Fallback processor: analyze imported audio files outside Pro Tools, create non-silent clip regions from file samples, use `ImportAudioToClipList` / `CreateAudioClips` / `SpotClipsByID` to place only retained regions, then call `CreateFadesBasedOnPreset` using a MixPrep-created 10 ms fade preset if Pro Tools exposes preset creation or if the preset already exists.

The fallback is more work but matches the required behavior: threshold `-60 dB`, 10 ms fade boundaries, minimum retained block `500 ms`.

## Architecture

### Proposed Modules

| Module | Responsibility |
| --- | --- |
| `mixprep.ptsl_client` | gRPC connection, registration, request sending, version handling |
| `mixprep.template_presets` | Load configured `.ptx` template presets from `templates/` |
| `mixprep.classify_files` | Classify import files by filename, channel count, duration, and optional user overrides |
| `mixprep.plan` | Convert preset + classified files into a deterministic session build plan |
| `mixprep.session_from_template` | Create a new session from a configured `.ptx`, or open a template for inspection |
| `mixprep.template_index` | Read template track list and existing output assignments into a route lookup |
| `mixprep.build_tracks` | Create import audio tracks and verified RoutingFolder tracks where needed |
| `mixprep.routing` | Assign created tracks to existing template signal paths |
| `mixprep.import_audio` | Import files to new tracks or clip list, then spot to prepared tracks |
| `mixprep.strip_silence` | Native probe plus fallback audio-region processor |
| `mixprep.manifest` | Persist created tracks, signal paths, imported files, and verification results |
| `mixprep.cli` | User commands |

### CLI Direction

| Command | Purpose |
| --- | --- |
| `mixprep session status` | Check PTSL connectivity |
| `mixprep preset list` | Show `default`, `pop`, `classical`, `atmos` |
| `mixprep preset inspect PRESET` | Show planned track and routing skeleton |
| `mixprep preset index-current --label LABEL --output index.json` | Read the currently open Pro Tools session/template into a PTSL template index |
| `mixprep preset parse-ui-dump page-1.txt ... --output ui.json` | Parse saved Pro Tools UI page dumps into UI-sourced input/output/object observations |
| `mixprep preset merge-ui index.json ui.json --output merged.json` | Merge UI-sourced Audio I/O and Atmos Object observations into a template index |
| `mixprep import AUDIO_DIR --preset PRESET` | Build preset structure, import classified audio, route tracks |
| `mixprep import ... --dry-run` | Print file classification and build plan without mutating session |
| `mixprep strip-silence --tracks imported` | Run post-import silence removal/fade workflow |
| `mixprep verify --manifest path.json` | Re-read session and validate created routing |

## Data Model

```python
@dataclass(frozen=True)
class Preset:
    name: Literal["pop", "classical", "atmos"]
    display_name: str
    template_path: Path
    template_group: str | None
    template_name: str | None
    routing_targets: dict[str, TemplateRoutingTarget]
    routing_rules: list[RoutingRule]
    file_rules: list[FileClassificationRule]
```

```python
@dataclass(frozen=True)
class TrackTemplate:
    name: str
    type: str
    format: str
    timebase: str = "TTimebase_Samples"
    parent_hint: str | None = None
    role: str | None = None
```

```python
```python
@dataclass(frozen=True)
class RoutingRule:
    source_track_pattern: str
    destination_role: str
```

```python
@dataclass(frozen=True)
class TemplateRoutingTarget:
    role: str
    reference_track_name: str
    expected_output_name: str
    expected_format: str
```

```python
@dataclass(frozen=True)
class ClassifiedAudioFile:
    path: str
    channel_count: int
    duration_seconds: float | None
    detected_role: str
    target_track: str
    confidence: Literal["exact", "pattern", "fallback", "manual"]
```

```python
@dataclass(frozen=True)
class StripSilenceSettings:
    threshold_db: float = -60.0
    fade_ms: float = 10.0
    minimum_region_ms: float = 500.0
```

## Implementation Roadmap

### Phase 1: PTSL Mutating Command Probes

Goal: before building production logic, confirm the exact behavior of mutating PTSL calls in a disposable Pro Tools session.

Tasks:

- Move existing request/registration helpers from scripts into `mixprep.ptsl_client`.
- Add a probe script or CLI command for:
  - `CreateNewTracks`
  - `SetTrackMainOutputAssignments`
  - `Import`
  - `ImportAudioToClipList`
  - `SpotClipsByID`
  - `CreateFadesBasedOnPreset`
- Keep `CreateSignalPath` documented as unavailable for Bus creation in v1 unless a future PTSL version proves otherwise.
- Record successful request body shapes in `docs/ptsl_grpc_plan.md` or a new `docs/ptsl_command_notes.md`.
- Confirm whether folder membership can be set. If not, document the first-version limitation.
- Confirm whether any native Strip Silence API exists outside the visible generated proto.

Outputs:

- Reusable PTSL client.
- Mutating command probe results.
- Known-good JSON payload examples.

### Phase 2: Template Preset Definitions

Goal: encode the three template-backed presets as declarative data, not hard-coded procedural branches.

Tasks:

- Create `presets/session_templates.yaml` with configurable `templates_dir` and per-preset `.ptx` filenames.
- Create placeholder documentation for the three required `.ptx` files.
- Preserve original template names including `Frist`, `Trible`, `Trible_Bed`, `LV_Verse`, `LV_Chorus`.
- Define routing targets by reference tracks that already exist in the template, for example a known `Drum`/`INS`/`Mastering` path rather than a path to create.
- Add schema validation tests.

Outputs:

- Checked-in template preset config.
- `mixprep preset list/inspect`.
- Fixture tests for preset loading.

### Phase 3: File Classification And Dry Run

Goal: classify audio before touching Pro Tools.

Tasks:

- Read source directory recursively.
- Detect channel count and duration using a local audio library.
- Classify by filename tokens:
  - drums: `kick`, `kk`, `sn`, `oh`, `room`, `tom`, `hh`, `ride`
  - bass: `bass`, `db` with context-sensitive orchestral handling
  - guitars: `agta`, `acoustic`, `egta`, `gtr`, `rhythm`, `solo`
  - vocals: `lv`, `lead`, `verse`, `chorus`, `bv`, `backing`
  - orchestra: `v1`, `v2`, `va`, `vc`, `ww`, `brass`, `bs`, `prec`, `piano`, `main`, `amb`
- Support manual override mapping file for ambiguous names.
- Produce a dry-run table: file -> role -> target track -> preset path.

Outputs:

- `ClassifiedAudioFile` list.
- `mixprep import --dry-run`.
- Tests for representative pop/classical/Atmos filenames.

### Phase 4: Session From Template, Track Build, Routing

Goal: create a new session from the selected template, index existing template routing, then create and route import tracks.

Tasks:

- Prefer `CId_CreateSession` with `create_from_template=True`, configured `template_group`, `template_name`, `session_name`, and `session_location`.
- Fallback to `CId_OpenSession` with `session_path` only for inspection or explicit template-open mode.
- After template load, call `GetTrackList` and `GetTrackMainOutputAssignments` to build a map from semantic route roles to existing `signalpath_id` values.
- Create import tracks in deterministic order with `CreateNewTracks`.
- Re-read `GetTrackList` after each logical batch.
- Assign routing with `SetTrackMainOutputAssignments`.
- Verify route groups with `GetTrackMainOutputAssignments`.
- Write a manifest containing template path, created tracks, resolved existing signal paths, and verification results.

Outputs:

- `mixprep import --preset PRESET --session-name NAME --session-location DIR --build-only`.
- Build manifest JSON.
- Integration tests using a fake PTSL adapter.

Reference Python flow:

```python
template = load_template_presets()["pop"]
session_id = ptsl.register()

ptsl.send(
    CId_CreateSession,
    {
        "session_name": requested_session_name,
        "create_from_template": True,
        "template_group": template.template_group,
        "template_name": template.template_name,
        "session_location": str(requested_session_dir),
        "file_type": "FType_WAV",
        "sample_rate": "SRate_48kHz",
        "bit_depth": "BitDepth_24",
    },
    session_id=session_id,
)

tracks = ptsl.get_track_list()
routing_index = build_template_routing_index(
    tracks=tracks,
    assignments=ptsl.get_track_main_output_assignments(track_ids=[t.id for t in tracks]),
    targets=template.routing_targets,
)

created = ptsl.create_new_tracks(
    number_of_tracks=len(import_tracks),
    track_name=first_batch_name_or_prefix,
    track_format="TFormat_Mono",
    track_type="TType_Audio",
    track_timebase="TTimebase_Samples",
    insertion_point_position="TIPoint_Last",
)
tracks = ptsl.get_track_list()
created_track_ids = resolve_created_track_ids(tracks, import_tracks)

for planned_track in import_tracks:
    target = routing_index[planned_track.destination_role]
    ptsl.set_track_main_output_assignments(
        track_ids=[created_track_ids[planned_track.name]],
        track_names=[],
        signalpath_ids=[target.signalpath_id],
    )

import_result = ptsl.import_audio_to_clip_list(
    file_list=[str(item.path) for item in classified_files],
    audio_operations="AOperations_AddAudio",
    destination_path="",
)

for item in classified_files:
    ptsl.spot_clips_by_id(
        src_clips=[import_result.clip_id_for(item.path)],
        dst_track_id=created_track_ids[item.target_track],
        dst_location_data=session_start_location(),
    )
```

### Phase 5: Audio Import

Goal: put classified source files onto the right tracks.

Tasks:

- Implement two import strategies:
  - Simple strategy: `CId_Import` with `MDestination_NewTrack`, then rename/route imported tracks.
  - Prepared-track strategy: `ImportAudioToClipList`, then `SpotClipsByID` to `dst_track_id`.
- Prefer prepared-track strategy once it is verified, because it best matches preset-created destinations.
- For pop/classical/Atmos presets, create the session from the configured `.ptx` first, then spot files into matching tracks.
- In v1, "template skeleton" means "session already derived from `.ptx`"; MixPrep only creates import tracks and routes them to existing template paths.
- Handle stereo files going to stereo targets and mono files going to mono targets; flag channel mismatches before mutation.

Outputs:

- Imported files placed at session start or selected location.
- Manifest entries linking files to tracks/clips.
- Warnings for unmatched or ambiguous files.

### Phase 6: Strip Silence

Goal: apply the required post-import cleanup.

Tasks:

- Implement `StripSilenceSettings` with defaults `-60 dB`, `10 ms`, `500 ms`.
- Probe direct/native Strip Silence support first.
- If native support is unavailable, implement offline region detection:
  - Read audio samples.
  - Convert threshold to amplitude from `-60 dBFS`.
  - Merge nearby non-silent spans when needed to avoid tiny gaps.
  - Drop retained spans shorter than `500 ms`.
  - Expand retained spans by 10 ms where source boundaries allow.
  - Spot retained regions to target tracks.
- Apply fades:
  - Prefer `CreateFadesBasedOnPreset` with a known 10 ms preset.
  - If preset creation is unavailable, document the required Pro Tools fade preset as an environment prerequisite.
- Keep original files unchanged.

Outputs:

- `mixprep strip-silence --manifest manifest.json`.
- Unit tests for region detection.
- Integration probe for fade command.

### Phase 7: Verification And Recovery

Goal: make mutating operations repeatable and debuggable.

Tasks:

- Every run writes a manifest before and after mutation.
- Verify:
  - expected track names exist
  - created signal paths exist
  - tracks route to expected path IDs
  - imported clips exist on expected tracks where PTSL can expose them
- Add `--resume manifest.json` for partial runs.
- Add `--no-strip-silence` for sessions where cleanup should be manual.
- Never delete existing user tracks unless a future explicit cleanup command is added.

Outputs:

- `mixprep verify`.
- Resume support.
- Clear failure messages with the next safe action.

## Known Risks

- Folder membership may not be controllable through the current PTSL proto. Routing correctness is higher priority than perfect UI nesting in v1.
- Direct Strip Silence is not visible in the generated PTSL command list. The fallback audio-region workflow may be required.
- Atmos Object routing is not confirmed by PTSL/ESI captures. The Pro Tools UI can expose the `OBJECT` column, but the current visible capture only confirms several return/delay tracks as `no object`; the first Atmos preset should build Bed routing only.
- Bus creation through `CreateSignalPath` is unavailable in the verified Stage 0 environment. Required paths must already exist in the `.ptx` template.
- Import-to-existing-track behavior must be verified; `Import` alone may create new tracks rather than placing files into prepared targets.
- `CreateSession create_from_template` may depend on Pro Tools template group/name registration rather than raw file path. Keep `OpenSession` and direct `.ptx` inspection as a fallback path.
- Local sandbox/network policy can block loopback TCP to `127.0.0.1:31416` even when Pro Tools is listening. MixPrep now preflights TCP and reports this as a permission problem instead of a generic gRPC timeout.

## Generic Template Analysis

Template understanding must not depend on Atmos, pop, or classical-specific branches. The generic analysis layer treats every template as a routing graph:

```bash
mixprep preset analyze-current --label any-template --output testing/template_analysis_any.json --index-output testing/template_index_any.json
mixprep preset analyze-index testing/template_index_atmos_outside_sandbox_ui_merged.json --output testing/template_analysis_atmos.json
```

`analyze-current` reads the open session with read-only PTSL calls and writes a generic graph analysis. `analyze-index` works offline from any saved template index or merged UI index.

The analysis reports `folder_tree`, `signalpath_groups`, `role_groups`, `receiver_tracks`, `stem_bus_candidates`, `ui_coverage`, and `risks`. Track names are weak hints only; PTSL track facts, signalpath IDs, and UI coverage gaps are stronger signals.

## Near-Term Priority

1. Add the three template-backed preset definitions and placeholder docs for required `.ptx` files.
2. Implement template preset loading from configurable `templates/` paths.
3. Implement file classification plus dry run.
4. Implement `pop` end to end first: create session from template, index existing routes, create import tracks, assign routing, import/spot files, verify.
5. Add `classical`, then `atmos`.
6. Build the full Pro Tools UI crawler that captures every visible page of Audio I/O and Atmos `OBJECT` values, then feeds `preset parse-ui-dump` and `preset merge-ui`.
7. Implement Strip Silence fallback if no native command is found.
