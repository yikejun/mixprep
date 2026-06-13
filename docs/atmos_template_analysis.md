# Dolby Atmos Template Analysis

Source data:

- `/tmp/ptsl_atmos.json` - 91-track `GetTrackList` capture.
- `/tmp/ptsl_atmos_routing.json` - 83-track output routing capture, grouped into 15 measured signal paths including one empty assignment.
- `/tmp/ptsl_atmos_esi.txt` - `ExportSessionInfoAsText`, including session settings and plug-in listing.

Session settings from `ExportSessionInfoAsText`: session name `杜比全景声流行混音模板`, 48 kHz, 24-bit, start timecode `00:00:00:00.00`, 30 Frame timecode, 40 audio tracks, 0 audio clips, and 0 audio files.

## Confirmed Track Inventory

The template contains 91 tracks:

| Track type | Format | Count | Meaning in this template |
| --- | --- | ---: | --- |
| `TType_Audio` | `TFormat_Mono` | 36 | Main mono import targets: close drums, bass, string sections, guitars, vocals |
| `TType_Audio` | `TFormat_Stereo` | 4 | Stereo import targets: `OH`, `Room`, `Piano 1`, `AGTA 1` |
| `TType_Aux` | `TFormat_7_1_2` | 4 | Atmos-format ambience/effect returns: `Drum_AtmosRoom`, `Piano_AtmosReverb`, `Strings_AtmosReverb`, `LV_AtmosReverb` |
| `TType_Aux` | `TFormat_LCR` | 3 | Orchestral main auxes: `Main 1`, `Main 2`, `Main 3` |
| `TType_Aux` | `TFormat_Mono` | 2 | Mono drum buses: `KK_Bus`, `SN_Bus` |
| `TType_Aux` | `TFormat_Stereo` | 20 | Stereo buses, room returns, reverbs, delays, and ambience returns |
| `TType_BasicFolder` | `TFormat_None` | 8 | Organization-only folders: `Bass`, `AGTA`, `EGTA`, `FX 1`, `R&H 1`, `Other 1`, `Reverb`, `Delay` |
| `TType_RoutingFolder` | `TFormat_7_1_2` | 12 | Bed-capable routing folders for drums, orchestra, piano, pads, backing vocals |
| `TType_RoutingFolder` | `TFormat_Mono` | 1 | `LV`, mono lead-vocal routing folder |
| `TType_RoutingFolder` | `TFormat_Stereo` | 1 | `Drum_ST`, stereo drum subfolder inside `Drum_Bed` |

There are no `TType_Master` tracks and no track named `Master` or `Mastering` in the `GetTrackList` capture. This is a major architectural difference from the pop and classical stereo templates: final output is handled through the Dolby Atmos Renderer path rather than a stereo master/mastering track inside the visible session track list.

The separate renderer query result supplied with the capture identifies a renderer output:

| Renderer path | Signal path ID | Type | Format |
| --- | --- | --- | --- |
| `Renderer Out` | `0x300003eb` | `SPType_Output` | `SFormat_Stereo` |

That renderer output is not represented as a `TType_Master` track in `GetTrackList`.

## Bed And Object Findings

### Confirmed Beds

The directly confirmed Atmos bed layer is the set of `TFormat_7_1_2` tracks. There are 16 such tracks:

| Track | Type | Parent | Role indicated by data |
| --- | --- | --- | --- |
| `Drum_Bed` | Routing folder | top level | 7.1.2 drum bed parent |
| `Orch_Bed` | Routing folder | top level | 7.1.2 orchestra bed parent |
| `Strings_Bed` | Routing folder | `Orch_Bed` | 7.1.2 strings bed subgroup |
| `First_Bed` | Routing folder | `Strings_Bed` | 7.1.2 first string pass bed subgroup |
| `Double_Bed` | Routing folder | `Strings_Bed` | 7.1.2 double string pass bed subgroup |
| `Trible_Bed` | Routing folder | `Strings_Bed` | 7.1.2 third string pass bed subgroup, spelling captured as `Trible` |
| `Brass_Bed` | Routing folder | `Orch_Bed` | 7.1.2 brass bed placeholder/subgroup |
| `WW_Bed` | Routing folder | `Orch_Bed` | 7.1.2 woodwind bed placeholder/subgroup |
| `Prec_Bed` | Routing folder | `Orch_Bed` | 7.1.2 percussion bed placeholder/subgroup |
| `Piano_Bed` | Routing folder | top level | 7.1.2 piano bed parent |
| `PAD_Bed` | Routing folder | top level | 7.1.2 pad reserve bed |
| `BV_Bed` | Routing folder | top level | 7.1.2 backing vocal bed parent |
| `Drum_AtmosRoom` | Aux | `Reverb` | 7.1.2 drum ambience return |
| `Piano_AtmosReverb` | Aux | `Reverb` | 7.1.2 piano ambience return |
| `Strings_AtmosReverb` | Aux | `Reverb` | 7.1.2 strings ambience return |
| `LV_AtmosReverb` | Aux | `Reverb` | 7.1.2 lead-vocal ambience return |

The word "bed" is not just naming style here. It is backed by the actual track format: these tracks are `TFormat_7_1_2`, and most of the main mix areas ultimately route to the same measured path used by top-level bed folders.

### Object Evidence

The three provided data files do not directly confirm any Renderer Object assignments:

| Evidence checked | Result |
| --- | --- |
| Track type list | No object-specific track type appears in `GetTrackList` |
| Track names | No track name explicitly contains `Object` |
| Track formats | No object-specific format appears; object candidates are still ordinary mono/stereo/LCR/7.1.2 tracks |
| Routing capture | Output entries are `output_signalpath_id` values only; no `SPType_RendererObject` field is present |
| Master track list | No master/mastering track exists; renderer finalization is external to visible tracks |

Therefore the safest conclusion is: this capture confirms a 7.1.2 bed-based Atmos template, but it does not confirm object routing. If objects exist in the Pro Tools session, they are not exposed by these three files in a way that can be named track-by-track.

The most plausible object-adjacent areas, without treating them as confirmed objects, are mono/stereo source tracks that use Waves Immersive Wrapper and feed Atmos bed structures. Examples include the string section audio tracks under `First_Bed`, `Double_Bed`, and `Trible_Bed`, plus vocal-related routing into `BV_Bed` and `LV`. In the captured data these are still routed into bed or mono folder paths, not into explicit Renderer Object paths.

### UI Object Column Follow-Up

A later Pro Tools UI inspection of the open `atmos.ptx` template confirmed that the Edit window can show an `OBJECT` column beside the Audio I/O selectors. The first visible page capture is stored at `testing/atmos_ui_object_capture_visible.json`.

That capture is not a full-template crawl yet. It only covers visible lower-template tracks including `Vocal_Room`, `LV_AtmosReverb`, `EGTA_Delay`, `Vocal_TapeDelay`, and `Vocal_Pingpang`. Several visible return/delay rows showed `no object` in the `OBJECT` column while their output appeared to point at a Bed path. This supports the bed-first interpretation; it does not prove that no object-assigned tracks exist elsewhere in the template.

A follow-up UI verification is stored at `testing/atmos_ui_template_verification.json`. It independently supports the prior track-role model visible in the Pro Tools Track List: bed areas are Routing Folder tracks, organizational areas are Basic Folder tracks, reverb/delay returns are Aux tracks, and visible return/delay I/O rows route to `Bed 1-10` with `OBJECT` set to `no object`.

Until a full UI crawl is available, store object state as UI-sourced metadata:

| UI object value | MixPrep classification |
| --- | --- |
| `no object` with a bed output | `renderer_bed_route` |
| Any non-empty value other than `no object` | `renderer_object_candidate` |
| Unreadable or off-screen value | `unknown_until_object_column_read` |

## Bed Layer Structure

The measured hierarchy is closer to a pop template adapted into Atmos beds than to a pure object-mix layout.

### Top-Level Bed Areas

| Area | Structure | Measured role |
| --- | --- | --- |
| Drums | `Drum_ST -> Drum_Bed` | Stereo drum substructure is embedded inside a 7.1.2 drum bed parent |
| Orchestra | `Strings_Bed`, `Brass_Bed`, `WW_Bed`, `Prec_Bed -> Orch_Bed` | Orchestral families feed a 7.1.2 orchestral parent |
| Piano | `Piano 1 -> Piano_Bed` | Stereo piano source is placed under a 7.1.2 piano bed parent |
| Pads | `PAD_Bed` | Empty/reserve 7.1.2 bed destination |
| Backing vocals | `BV 1-4 -> BV_Bed` | Mono backing vocals feed a 7.1.2 backing-vocal bed parent |
| Lead vocal | `LV_Verse`, `LV_Chorus -> LV` plus `LV_AtmosReverb` | Lead vocal source folder is mono, but its Atmos reverb return is 7.1.2 |

### Strings Bed

The strings section is the deepest bed hierarchy:

`string sources -> First_Bed / Double_Bed / Trible_Bed -> Strings_Bed -> Orch_Bed -> main 7.1.2 bed path`

| Pass | Source tracks | Measured output ID | Parent flow |
| --- | --- | --- | --- |
| `First_Bed` | `Main 1` LCR, `Amb 1` stereo, `V1 1`, `V2 1`, `VA 1`, `VC 1`; `DB 1` has no output assignment | `0x300002d0`; `DB 1` empty | `First_Bed -> 0x300002cf -> Strings_Bed` |
| `Double_Bed` | `Main 2` LCR, `Amb 2` stereo, `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2` | `0x300002d1` | `Double_Bed -> 0x300002cf -> Strings_Bed` |
| `Trible_Bed` | `Main 3` LCR, `Amb 3` stereo, `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3` | `0x300002d2` | `Trible_Bed -> 0x300002cf -> Strings_Bed` |
| `Strings_Bed` | `First_Bed`, `Double_Bed`, `Trible_Bed`, `Strings_ER`, `Strings_Tail` | `0x300001d2` for `Strings_Bed`; `0x300002cf` for pass folders/returns | `Strings_Bed -> Orch_Bed` |

`Main 1`, `Main 2`, and `Main 3` are the only `TFormat_LCR` tracks. They appear as LCR main mic/main aux returns inside the three string bed passes. They are not master tracks.

`DB 1` is the only routed-track entry with an empty `output_signalpath_id`. Because neighboring first-pass string tracks route to `0x300002d0`, this is likely a setup omission, but that is an inference. The raw data only confirms that `DB 1` currently has no captured output assignment.

## Measured Routing Architecture

`/tmp/ptsl_atmos_routing.json` contains 83 routed-track entries from a 91-track session. The absent tracks are the eight `TType_BasicFolder` tracks, which is expected because basic folders are organizational. Among the 83 entries, `DB 1` is present but has an empty output assignment.

The destination labels below are inferred from track names, hierarchy, and repeated groupings. The IDs are the measured PTSL values.

| Signal path ID | Inferred bus/output | Tracks routed to this path | Meaning |
| --- | --- | --- | --- |
| empty | Unassigned | `DB 1` | No captured route; likely setup omission, not a valid bus |
| `0x300001d1` | `Drum_ST` / stereo sub-bed path | `Drum_ST`, `OH`, `Room`, `BV_Bed` | Stereo drum subpath and backing-vocal bed output share this measured ID |
| `0x300001d2` | `Orch_Bed` input | `Strings_Bed`, `Brass_Bed`, `WW_Bed`, `Prec_Bed` | Orchestral bed families feed the orchestral bed parent |
| `0x300001d3` | `Piano_Bed` input | `Piano 1` | Stereo piano source feeds the piano bed parent |
| `0x300001d4` | Drum stereo bus path | `KK_Bus`, `SN_Bus`, `T1`, `T2`, `T3`, `HH`, `Ride`, `Crush`, `SN_Tail`, `Drum_Room` | Drum buses, spot mics, and stereo drum reverbs feed the drum stereo subpath |
| `0x300001d9` | `LV` input | `LV_Verse`, `LV_Chorus` | Lead-vocal section tracks feed mono lead-vocal folder |
| `0x300001dc` | `SN_Bus` input | `SN_TOP`, `SN_BOTTOM` | Snare close mics feed mono snare bus |
| `0x300001dd` | `KK_Bus` input | `KK_IN`, `KK_OUT` | Kick close mics feed mono kick bus |
| `0x300001de` | `RythGTA_Bus` input | `EGTA_RythL`, `EGTA_RythR` | Electric rhythm guitars feed stereo rhythm guitar bus |
| `0x3000020a` | Main 7.1.2 bed path / renderer-facing bed route | `Drum_Bed`, `Bass 1`, `Orch_Bed`, `Piano_Bed`, `AGTA 1`, `AGTA_Solo`, `RythGTA_Bus`, `EGTA_Solo`, `PAD_Bed`, `LV`, `Drum_AtmosRoom`, `Piano_Room`, `Piano_Hall`, `Piano_AtmosReverb`, `Strings_AtmosReverb`, `AGTA_Plate`, `EGTA_Reverb`, `Effect_Space`, `Effect_Hall`, `Vocal_Hall`, `Vocal_Plate`, `Vocal_Room`, `LV_AtmosReverb`, `EGTA_Delay`, `Vocal_TapeDelay`, `Vocal_Pingpang` | Primary mix convergence path for beds, sources, and returns |
| `0x300002cf` | `Strings_Bed` input | `First_Bed`, `Double_Bed`, `Trible_Bed`, `Strings_ER`, `Strings_Tail` | String pass beds and string stereo reverbs feed strings bed |
| `0x300002d0` | `First_Bed` input | `Main 1`, `Amb 1`, `V1 1`, `V2 1`, `VA 1`, `VC 1` | First string pass input path; `DB 1` missing |
| `0x300002d1` | `Double_Bed` input | `Main 2`, `Amb 2`, `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2` | Second string pass input path |
| `0x300002d2` | `Trible_Bed` input | `Main 3`, `Amb 3`, `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3` | Third string pass input path |
| `0x300002d7` | `BV_Bed` input | `BV 1`, `BV 2`, `BV 3`, `BV 4` | Backing vocal mono tracks feed backing-vocal bed |

Measured high-level flow:

`sources and local returns -> mono/stereo/LCR subpaths -> 7.1.2 bed folders/returns -> main 7.1.2 bed path -> Dolby Atmos Renderer -> Renderer Out`

This differs from the stereo templates, where the measured flow ends at `Mastering -> Master 1` or equivalent stereo output.

## Bed Versus Traditional Stereo Routing

The Atmos template keeps many traditional stereo-template building blocks, but changes the final organization layer.

| Area | Stereo pop/classical template behavior | Atmos template behavior |
| --- | --- | --- |
| Final output | Visible `Mastering` aux and/or `Master 1` stereo master track | No visible master/mastering track; renderer handles final output |
| Main mix format | Stereo buses and stereo master path | Multiple `TFormat_7_1_2` routing folders and aux returns |
| Section folders | `Drum`, `Strings`, `BV`, etc. often stereo routing folders | Key sections become explicit `_Bed` 7.1.2 routing folders |
| Orchestral main mics | Stereo main/room auxes in the classical template | `Main 1/2/3` are LCR inside 7.1.2 string bed passes |
| Reverbs | Mostly stereo returns feeding instrument/vocal/mastering stems | Mix of stereo returns and 7.1.2 Atmos returns feeding the main bed route |
| Master processing | Stereo limiters/mastering plug-ins on `Mastering`/`Master 1` | 7.1.2 limiters/EQ appear in plug-in inventory; final output is renderer-based |

The template is not a total rewrite into object-only Atmos. It is a hybrid: familiar mono/stereo source tracks and buses are retained, then lifted into 7.1.2 bed parents and 7.1.2 ambience returns.

## Immersive Wrapper Role

The ESI plug-in listing reports 45 active Waves Immersive Wrapper instances:

| Stems | Instances |
| --- | ---: |
| `Mono / Mono` | 30 active |
| `Stereo / Stereo` | 6 active |
| `LCR / LCR` | 6 active |
| `7.1.2 / 7.1.2` | 3 active |

Track-level ESI entries show the wrapper clearly on the mono string section tracks:

| Tracks | Captured plug-ins |
| --- | --- |
| `V1 1`, `V2 1`, `VA 1`, `VC 1`, `DB 1` | Two `Immersive Wrapper (mono)` instances each; Pro-Q 3 on `V1`, `V2`, `VA` only |
| `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2` | Two `Immersive Wrapper (mono)` instances each; Pro-Q 3 on `V1`, `V2`, `VA` only |
| `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3` | Two `Immersive Wrapper (mono)` instances each; Pro-Q 3 on `V1`, `V2`, `VA` only |

The data supports the following conservative interpretation:

1. The template keeps many source tracks mono, stereo, or LCR.
2. Immersive Wrapper is used heavily at those source/subpath formats, including mono, stereo, LCR, and 7.1.2 instances.
3. In context, it functions as a format bridge and spatial preparation layer before signals enter 7.1.2 bed folders or Atmos returns.

The specific processing choices inside each wrapper instance are not available in the ESI text. Do not infer exact pan positions, divergence, height placement, object mode, or renderer object assignment from the instance count alone.

## Plug-In Inventory

Complete plug-in listing from `ExportSessionInfoAsText`:

| Manufacturer | Plug-in | Version | Stems | Instances |
| --- | --- | --- | --- | --- |
| Avid | Time Adjuster | 25.12.1d133 | Mono / Mono | 4 active |
| BABY Audio | Comeback Kid | 1.6 | Stereo / Stereo | 1 active, 1 bypassed |
| FabFilter | FabFilter Pro-L 2 | 2.24 | 7.1.2 / 7.1.2 | 2 active |
| FabFilter | FabFilter Pro-Q 3 | 3.27 | Stereo / Stereo | 1 active |
| FabFilter | FabFilter Pro-Q 3 | 3.27 | Mono / Mono | 13 active |
| FabFilter | FabFilter Pro-Q 4 | 4.02 | 7.1.2 / 7.1.2 | 1 active |
| FabFilter | FabFilter Pro-Q 4 | 4.02 | Mono / Mono | 2 active |
| LiquidSonics | CinematicRoomsProfessinl | 1.3.5 | 7.1.2 / 7.1.2 | 4 active |
| Native Instruments | Raum | 1.3.3 | Stereo / Stereo | 2 active, 1 bypassed |
| Plugin Alliance | bx_console SSL 4000 E | v1.7.1 | Mono / Mono | 7 active |
| Plugin Alliance | bx_delay2500 | v1.8.1 | Stereo / Stereo | 1 bypassed |
| SIR Audio Tools | StandardCLIP | 1.0.0 | Mono / Mono | 2 active |
| Universal Audio | UAD Hits Chamb | 101 | Stereo / Stereo | 1 inactive |
| Universal Audio | UAD EMT 140 | 110 | Stereo / Stereo | 2 active, 1 inactive |
| Universal Audio | UAD UA 1176 Rev A | 104 | Mono / Mono | 2 active |
| Universal Audio | UAD Lexicon 480L | 100 | Stereo / Stereo | 1 inactive |
| Universal Audio (UADx) | UADx Pultec EQP-1A EQ | 1279 | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | UADx Pultec EQP-1A EQ | 1279 | Mono / Mono | 1 active |
| Universal Audio (UADx) | UADx Pultec HLF-3C EQ | 1293 | Stereo / Stereo | 1 inactive |
| Universal Audio (UADx) | UADx Pultec HLF-3C EQ | 1293 | Mono / Mono | 1 inactive |
| Universal Audio (UADx) | UADx Pultec MEQ-5 EQ | 1281 | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | UADx Pultec MEQ-5 EQ | 1281 | Mono / Mono | 1 active |
| Universal Audio (UADx) | API 2500 | 1615 | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | UADx Pure Plate Reverb | 1604 | Stereo / Stereo | 1 bypassed |
| Universal Audio (UADx) | UADx Sound City Studios | 821 | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | Ocean Way | 80 | Stereo / Stereo | 2 active |
| Valhalla DSP, LLC | ValhallaDelay | 2.5.2 | Stereo / Stereo | 1 bypassed |
| Valhalla DSP, LLC | ValhallaPlate | 1.6.8 | Stereo / Stereo | 1 bypassed |
| Valhalla DSP, LLC | ValhallaVintageVerb | 4.0.5 | Stereo / Stereo | 1 bypassed |
| Waves Audio | Immersive Wrapper | 16.4.31.124 | 7.1.2 / 7.1.2 | 3 active |
| Waves Audio | Immersive Wrapper | 16.4.31.124 | LCR / LCR | 6 active |
| Waves Audio | Immersive Wrapper | 16.4.31.124 | Stereo / Stereo | 6 active |
| Waves Audio | Immersive Wrapper | 16.4.31.124 | Mono / Mono | 30 active |
| Waves Audio | CLA EchoSphere | 16.0.119.120 | Stereo / Stereo | 1 active |
| Waves Audio | CLA Epic | 16.0.119.120 | Stereo / Stereo | 1 active |
| Waves Audio | IR1 full | 16.0.119.120 | Stereo / Stereo | 3 active |
| Waves Audio | Abbey Road J37 Tape | 16.0.119.120 | Stereo / Stereo | 1 active |

Two plug-in changes are especially important compared with the previous stereo captures:

1. LiquidSonics `CinematicRoomsProfessinl` appears as four active `7.1.2 / 7.1.2` instances, matching the addition of Atmos-format ambience returns.
2. Waves Immersive Wrapper appears 45 times across mono, stereo, LCR, and 7.1.2 formats, indicating a systematic format-bridging/spatial-prep layer.

## Key Differences From The Pop Template

| Area | Stereo pop template | Atmos template |
| --- | --- | --- |
| Track count | 90 tracks | 91 tracks |
| Master path | `INS` and `VOC` feed `Mastering`, then `Master 1` | No `INS`, `VOC`, `Mastering`, or `Master 1`; bed paths converge toward renderer |
| Section architecture | Mostly stereo routing folders and auxes | Many section parents converted to `TFormat_7_1_2` `_Bed` folders |
| Vocals | `BV` stereo routing folder and `LV` mono routing folder feed stems | `BV_Bed` is 7.1.2; `LV` remains mono but has `LV_AtmosReverb` 7.1.2 return |
| Orchestra | `Orch -> INS`, with `Strings` nested inside | `Orch_Bed` with `Strings_Bed`, `Brass_Bed`, `WW_Bed`, `Prec_Bed` |
| Strings | Stereo pass folders `First`, `Double`, `Trible` | 7.1.2 pass folders `First_Bed`, `Double_Bed`, `Trible_Bed`; `Main 1/2/3` become LCR |
| Effects | Mostly stereo reverbs/delays | Stereo returns plus dedicated 7.1.2 Atmos room/reverb returns |
| Plug-ins | Stereo mastering and traditional stereo/multi-mono processing | 7.1.2 reverbs/EQ/limiters and 45 Immersive Wrapper instances |

This template preserves much of the pop template's musical coverage: drums, bass, piano, orchestra, guitars, pads, backing vocals, lead vocal, reverbs, and delays. The key difference is that the top-level destination model is bed-oriented instead of stereo stem/master-oriented.

## Key Differences From The Classical Template

| Area | Classical template | Atmos template |
| --- | --- | --- |
| Scope | Focused orchestral template | Full pop/Atmos template with drums, band, orchestra, guitars, vocals, effects |
| Family format | Stereo routing folders | Orchestral parents and passes are 7.1.2 bed routing folders |
| Main tracks | Stereo `ST_Main`, `WW_Main`, `BS_Main` auxes | LCR `Main 1/2/3` inside string bed passes |
| Mastering | `Mastering -> Master 1` stereo-style final path | No visible master/mastering track; renderer handles final output |
| Reverb | Two stereo global returns | Multiple stereo returns plus four 7.1.2 Atmos ambience returns |
| Objects | No object evidence | Still no directly confirmed object evidence in these files |
| Plug-in footprint | Minimal: Pro-Q 3 and IR1 | Large pop/Atmos processing stack, especially Immersive Wrapper and Cinematic Rooms |

The Atmos template borrows the classical string pass idea, but places it inside 7.1.2 bed folders and combines it with the larger pop-mix routing vocabulary.

## Implications For MixPrep

1. Treat `TFormat_7_1_2` tracks as confirmed bed-capable structures. The 12 routing folders and 4 aux returns are the core Atmos architecture.

2. Do not model this as a conventional stereo template with a hidden master. The captured track list has no master or mastering track, and renderer output is separate from session track inventory.

3. Do not mark any track as a confirmed object from these files alone. Store object status as unknown or unconfirmed unless a future API capture exposes `SPType_RendererObject`, object IDs, or renderer object assignments.

4. Preserve the measured output IDs exactly, including the empty `DB 1` assignment. It is useful to flag `DB 1` as a likely routing omission, but the raw value should remain empty.

5. Represent Immersive Wrapper as a format/spatial preparation layer, not as proof of object routing. It appears on mono, stereo, LCR, and 7.1.2 stems and is especially systematic on string section tracks.

6. Separate UI hierarchy from audio routing. For example, `BV_Bed` is a top-level 7.1.2 folder but routes to `0x300001d1`, while many unrelated sources and returns converge on `0x3000020a`.

7. Keep basic folders organization-only. `Bass`, `AGTA`, `EGTA`, `FX 1`, `R&H 1`, `Other 1`, `Reverb`, and `Delay` do not appear as routed entries because they are not audio-routing surfaces.

8. Preserve captured spellings such as `Trible_Bed` and `CinematicRoomsProfessinl`. Normalized labels can be added separately, but the original names matter for matching Pro Tools data.
