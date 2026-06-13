# Classical Template Analysis

Source data:

- `/tmp/ptsl_classical.json` - 44-track `GetTrackList` capture.
- `/tmp/ptsl_classical_routing.json` - 42-track main output routing capture, grouped into 14 measured signal paths.
- `/tmp/ptsl_classical_esi.txt` - `ExportSessionInfoAsText`, including session settings and plug-in listing.

Session settings from `ExportSessionInfoAsText`: session name `古典混音模板`, 48 kHz, 24-bit, WAVE session media format implied by the template brief, start timecode `00:00:00:00.00`, 30 Frame timecode, 15 audio tracks, 0 audio clips, and 0 audio files.

## Confirmed Track Inventory

The template contains 44 tracks:

| Track type | Format | Count | Meaning in this template |
| --- | --- | ---: | --- |
| `TType_Audio` | `TFormat_Mono` | 15 | Mono orchestral section import targets: `V1`, `V2`, `VA`, `VC`, `DB` across three string passes |
| `TType_Aux` | `TFormat_Stereo` | 12 | Stereo main/room/effect buses: string/woodwind/brass main mics, global reverb returns, mastering aux |
| `TType_BasicFolder` | `TFormat_None` | 2 | Pure organization folders: `Other`, `Reverb` |
| `TType_RoutingFolder` | `TFormat_Stereo` | 14 | Stereo orchestral routing folders and pass-level subgroups |
| `TType_Master` | `TFormat_Stereo` | 1 | Final master output track |

All tracks are sample-based (`TTimebase_Samples`) and medium height. The capture has no clips or automation. Most audio and aux child tracks are closed in the UI, while top-level routing folders are open; this matches a clean template prepared for later import rather than an active mix session.

## Track List

| # | Track | Type | Format | Color | Parent / level |
| ---: | --- | --- | --- | --- | --- |
| 1 | `Strings` | Routing folder | Stereo | `#ffc0c514` | top level |
| 2 | `ST_Frist` | Routing folder | Stereo | `#ff1969a4` | `Strings` |
| 3 | `ST_Main 1` | Aux | Stereo | `#ff324a0c` | `Strings / ST_Frist` |
| 4 | `V1 1` | Audio | Mono | `#ff13355f` | `Strings / ST_Frist` |
| 5 | `V2 1` | Audio | Mono | `#ff13355f` | `Strings / ST_Frist` |
| 6 | `VA 1` | Audio | Mono | `#ff13355f` | `Strings / ST_Frist` |
| 7 | `VC 1` | Audio | Mono | `#ff13355f` | `Strings / ST_Frist` |
| 8 | `DB 1` | Audio | Mono | `#ff13355f` | `Strings / ST_Frist` |
| 9 | `ST_Double` | Routing folder | Stereo | `#ff1969a4` | `Strings` |
| 10 | `ST_Main 2` | Aux | Stereo | `#ff324a0c` | `Strings / ST_Double` |
| 11 | `V1 2` | Audio | Mono | `#ff13355f` | `Strings / ST_Double` |
| 12 | `V2 2` | Audio | Mono | `#ff13355f` | `Strings / ST_Double` |
| 13 | `VA 2` | Audio | Mono | `#ff13355f` | `Strings / ST_Double` |
| 14 | `VC 2` | Audio | Mono | `#ff13355f` | `Strings / ST_Double` |
| 15 | `DB 2` | Audio | Mono | `#ff13355f` | `Strings / ST_Double` |
| 16 | `ST_Trible` | Routing folder | Stereo | `#ff1969a4` | `Strings` |
| 17 | `ST_Main 3` | Aux | Stereo | `#ff324a0c` | `Strings / ST_Trible` |
| 18 | `V1 3` | Audio | Mono | `#ff13355f` | `Strings / ST_Trible` |
| 19 | `V2 3` | Audio | Mono | `#ff13355f` | `Strings / ST_Trible` |
| 20 | `VA 3` | Audio | Mono | `#ff13355f` | `Strings / ST_Trible` |
| 21 | `VC 3` | Audio | Mono | `#ff13355f` | `Strings / ST_Trible` |
| 22 | `DB 3` | Audio | Mono | `#ff13355f` | `Strings / ST_Trible` |
| 23 | `WW` | Routing folder | Stereo | `#ff2ec60f` | top level |
| 24 | `WW_Frist` | Routing folder | Stereo | `#ff1969a4` | `WW` |
| 25 | `WW_Main 1` | Aux | Stereo | `#ff324a0c` | `WW / WW_Frist` |
| 26 | `WW_Double` | Routing folder | Stereo | `#ff1969a4` | `WW` |
| 27 | `WW_Main 2` | Aux | Stereo | `#ff324a0c` | `WW / WW_Double` |
| 28 | `WW_Trible` | Routing folder | Stereo | `#ff1969a4` | `WW` |
| 29 | `WW_Main 3` | Aux | Stereo | `#ff324a0c` | `WW / WW_Trible` |
| 30 | `Brass` | Routing folder | Stereo | `#ffbd1e0d` | top level |
| 31 | `BS_Frist` | Routing folder | Stereo | `#ff1969a4` | `Brass` |
| 32 | `BS_Main 1` | Aux | Stereo | `#ff324a0c` | `Brass / BS_Frist` |
| 33 | `BS_Double` | Routing folder | Stereo | `#ff1969a4` | `Brass` |
| 34 | `BS_Main 2` | Aux | Stereo | `#ff324a0c` | `Brass / BS_Double` |
| 35 | `BS_Trible` | Routing folder | Stereo | `#ff1969a4` | `Brass` |
| 36 | `BS_Main 3` | Aux | Stereo | `#ff324a0c` | `Brass / BS_Trible` |
| 37 | `Prec` | Routing folder | Stereo | `#ff41005f` | top level |
| 38 | `Piano` | Routing folder | Stereo | `#ff1c4afc` | top level |
| 39 | `Other` | Basic folder | None | `#ff1969a4` | top level |
| 40 | `Reverb` | Basic folder | None | `#ff7b0066` | top level |
| 41 | `Reverb_ER` | Aux | Stereo | `#ff324a0c` | `Reverb` |
| 42 | `Reverb_Tail` | Aux | Stereo | `#ff324a0c` | `Reverb` |
| 43 | `Mastering` | Aux | Stereo | `#ff324a0c` | top level |
| 44 | `Master 1` | Master | Stereo | `#ff47000b` | top level |

Important naming note: `Frist` and `Trible` are captured spellings in the Pro Tools template. MixPrep should preserve the original track names and only normalize them in separate semantic labels if needed.

## Measured Routing Architecture

`/tmp/ptsl_classical_routing.json` contains 42 routed tracks and 14 unique `output_signalpath_id` values. The two tracks absent from the routing capture are `Other` and `Reverb`, both `TType_BasicFolder`; this confirms they are organizational folders, not audio routing surfaces.

The destination names below are inferred from track names, parent folders, and repeated signal path groupings. The IDs are measured PTSL values. A few pass-level IDs are reused across neighboring orchestral families, so MixPrep should store the measured ID grouping separately from any inferred destination bus label.

| Signal path ID | Inferred bus/output | Tracks routed to this path | Meaning |
| --- | --- | --- | --- |
| `0x30000139` | Main Output / monitor path | `Mastering`, `Master 1` | Final output path. Both the mastering aux and master fader target the same physical/monitor output. |
| `0x3000013c` | `Strings` bus input | `ST_Frist`, `ST_Double`, `ST_Trible` | Three string pass folders feed the string parent. |
| `0x3000013d` | `ST_Frist` bus input | `ST_Main 1`, `V1 1`, `V2 1`, `VA 1`, `VC 1`, `DB 1` | First string pass: stereo main mic plus mono string sections. |
| `0x3000013e` | `ST_Double`-related input | `ST_Main 2` | Second string main mic has its own measured path. Section tracks for pass 2 appear on `0x30000142`, so this path is not sufficient by itself to reconstruct the whole `ST_Double` subgroup. |
| `0x3000013f` | `ST_Trible`-related input | `ST_Main 3` | Third string main mic has its own measured path. Section tracks for pass 3 appear on `0x30000143`. |
| `0x30000140` | `WW` bus input | `WW_Frist`, `WW_Double`, `WW_Trible` | Three woodwind pass folders feed the woodwind parent. |
| `0x30000141` | `WW_Frist` bus input | `WW_Main 1` | First woodwind main/room aux feeds the first woodwind pass folder. No mono WW section import tracks are present. |
| `0x30000142` | Shared pass-2 subgroup path | `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2`, `WW_Main 2` | Measured ID groups second-pass string sections with the second woodwind main aux. This is a real capture result and should be treated as a shared or ambiguous path until a bus-name API is available. |
| `0x30000143` | Shared pass-3 subgroup path | `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3`, `WW_Main 3` | Measured ID groups third-pass string sections with the third woodwind main aux. Same ambiguity as pass 2. |
| `0x30000144` | `Brass` bus input | `BS_Frist`, `BS_Double`, `BS_Trible` | Three brass pass folders feed the brass parent. |
| `0x30000145` | `BS_Frist` bus input | `BS_Main 1` | First brass main/room aux feeds the first brass pass folder. |
| `0x30000146` | `BS_Double` bus input | `BS_Main 2` | Second brass main/room aux feeds the second brass pass folder. |
| `0x30000147` | `BS_Trible` bus input | `BS_Main 3` | Third brass main/room aux feeds the third brass pass folder. |
| `0x3000017d` | `Mastering` input | `Strings`, `WW`, `Brass`, `Prec`, `Piano`, `Reverb_ER`, `Reverb_Tail` | Top-level orchestral families, reserved percussion/piano folders, and global reverb returns feed the mastering aux. |

Measured final stem path:

`family sources -> pass routing folder -> family routing folder -> Mastering -> Main Output`

There is no measured `INS`/`VOC` split in this template. The classical template is organized as one orchestral music stem feeding `Mastering` directly.

### Strings

The string structure is the only family with mono section import tracks:

| Group | Source tracks | Measured path | Parent flow |
| --- | --- | --- | --- |
| `ST_Frist` | `ST_Main 1`, `V1 1`, `V2 1`, `VA 1`, `VC 1`, `DB 1` | `0x3000013d` | `ST_Frist -> 0x3000013c -> Strings` |
| `ST_Double` | `ST_Main 2`; `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2` | `0x3000013e` for `ST_Main 2`; `0x30000142` for mono sections | `ST_Double -> 0x3000013c -> Strings` |
| `ST_Trible` | `ST_Main 3`; `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3` | `0x3000013f` for `ST_Main 3`; `0x30000143` for mono sections | `ST_Trible -> 0x3000013c -> Strings` |

The source naming models three orchestral passes or layers: first, double, and triple. Each pass contains five mono string sections: first violins (`V1`), second violins (`V2`), violas (`VA`), cellos (`VC`), and double basses (`DB`).

### Woodwinds, Brass, Percussion, Piano

Woodwinds and brass are prepared as pass-level routing folders with stereo main aux inputs, but they do not contain mono section audio tracks in this capture.

| Family | Measured internal structure | Parent flow |
| --- | --- | --- |
| `WW` | `WW_Frist`, `WW_Double`, `WW_Trible`; stereo auxes `WW_Main 1`, `WW_Main 2`, `WW_Main 3` | pass folders -> `0x30000140` -> `WW -> 0x3000017d -> Mastering` |
| `Brass` | `BS_Frist`, `BS_Double`, `BS_Trible`; stereo auxes `BS_Main 1`, `BS_Main 2`, `BS_Main 3` | pass folders -> `0x30000144` -> `Brass -> 0x3000017d -> Mastering` |
| `Prec` | Top-level stereo routing folder only | `Prec -> 0x3000017d -> Mastering` |
| `Piano` | Top-level stereo routing folder only | `Piano -> 0x3000017d -> Mastering` |

`Prec` and `Piano` are valid routed future import destinations, not unused tracks.

### Reverb And Other

`Reverb` is a basic folder containing two stereo aux returns:

| Return | Measured route | Interpretation |
| --- | --- | --- |
| `Reverb_ER` | `0x3000017d -> Mastering` | Early-reflection return feeding the full orchestral master path |
| `Reverb_Tail` | `0x3000017d -> Mastering` | Tail return feeding the full orchestral master path |

`Other` is a basic folder with no child tracks and no measured routing entry. It is currently organization-only.

## Plug-in Inventory

Complete plug-in listing from `ExportSessionInfoAsText`:

| Manufacturer | Plug-in | Version | Format | Stems | Instances |
| --- | --- | --- | --- | --- | --- |
| FabFilter | FabFilter Pro-Q 3 | 3.27 | AAX Native | Mono / Mono | 9 active |
| Waves Audio | IR1 full | 16.0.119.120 | AAX Native | Stereo / Stereo | 2 active |

Track-level plug-ins captured in the ESI:

| Tracks | Plug-ins |
| --- | --- |
| `V1 1`, `V2 1`, `VA 1` | FabFilter Pro-Q 3 (mono) |
| `V1 2`, `V2 2`, `VA 2` | FabFilter Pro-Q 3 (mono) |
| `V1 3`, `V2 3`, `VA 3` | FabFilter Pro-Q 3 (mono) |
| `VC 1`, `DB 1`, `VC 2`, `DB 2`, `VC 3`, `DB 3` | No plug-ins listed on the audio track entry |

The ESI plug-in summary reports two active stereo IR1 instances, but the track listing only includes the 15 audio tracks. Because aux tracks are not listed in the ESI track section, the two IR1 instances are most likely on `Reverb_ER` and `Reverb_Tail`; this is an inference, not directly confirmed by the track-level listing.

## Color Coding

| Color | Used by | Meaning |
| --- | --- | --- |
| `#ff13355f` | All mono audio tracks | Universal import/audio target color |
| `#ff324a0c` | All stereo aux tracks including `Mastering` | Aux, main mic, reverb, and mastering bus color |
| `#ff47000b` | `Master 1` | Final master output |
| `#ffc0c514` | `Strings` | String family parent |
| `#ff2ec60f` | `WW` | Woodwind family parent |
| `#ffbd1e0d` | `Brass` | Brass family parent |
| `#ff41005f` | `Prec` | Percussion reserve |
| `#ff1c4afc` | `Piano` | Piano reserve |
| `#ff7b0066` | `Reverb` | Reverb organization folder |
| `#ff1969a4` | Pass folders plus `Other` | First/double/triple pass grouping color; also reused by `Other` |

Implementation implication: colors are useful for broad categorization, but `#ff1969a4` is reused for both pass folders and the `Other` basic folder. Classification should combine track name, type, format, parent, and color.

## Key Differences From The Pop Template

| Area | Pop template | Classical template |
| --- | --- | --- |
| Scale | 90 tracks, 40 audio tracks in ESI | 44 tracks, 15 audio tracks in ESI |
| Musical scope | Full pop mix: drums, bass, piano, orchestra, guitars, pads, FX, backing vocals, lead vocals | Focused orchestral template: strings, woodwinds, brass, percussion, piano, global reverb |
| Stem architecture | `INS` and `VOC` stems feed `Mastering`; vocal and instrument paths are separated | No vocal/instrument stem split; top-level orchestral families and reverb returns feed `Mastering` directly |
| Routing depth | Many instrument-specific buses plus vocal/effect returns | Repeating family/pass hierarchy: family -> first/double/triple pass -> main/section sources |
| Audio import targets | Many mono and stereo import tracks across band/vocal sections | Only 15 mono string section import tracks; WW/brass/piano/percussion are currently routed folders or aux placeholders |
| Plug-in footprint | Large mix-ready chain across EQ, compression, reverbs, delays, limiters, mastering | Minimal processing: mono Pro-Q 3 on upper string sections and two IR1 convolution reverbs |
| Effects layout | Multiple instrument and vocal reverbs/delays, often feeding specific stems | Two global reverb returns (`Reverb_ER`, `Reverb_Tail`) feeding `Mastering` |
| Basic folders | Six organization-only folders in the pop capture | Two organization-only folders: `Other`, `Reverb` |
| Naming semantics | Instrument/role names plus vocal section names | Orchestral abbreviations and pass labels; includes captured misspellings `Frist` and `Trible` |
| Routing ambiguity | Most signal paths map cleanly to named buses | Some pass-level IDs are shared or ambiguous (`0x30000142`, `0x30000143`) and should not be over-normalized |

## Implications For MixPrep

1. Model classical templates as hierarchical orchestral families, not as pop-style stems. The important semantic axes are family (`Strings`, `WW`, `Brass`, `Prec`, `Piano`) and pass (`Frist`, `Double`, `Trible`), not drums/bass/vocal categories.

2. Preserve measured routing IDs exactly. In this capture, `0x30000142` and `0x30000143` group tracks across string and woodwind contexts; a future bus-name resolver can improve labels, but the raw `output_signalpath_id` grouping is the reliable source of truth.

3. Treat `TType_BasicFolder` as organization only. `Other` and `Reverb` should not be considered signal buses even though `Reverb` contains routed aux returns.

4. Separate track hierarchy from audio routing. Parent folder membership explains UI organization, while `output_signalpath_id` explains audio flow. Both are required to reconstruct the template correctly.

5. Add orchestral abbreviation semantics to MixPrep's classifier: `V1`, `V2`, `VA`, `VC`, `DB`, `WW`, `BS`, `Prec`, plus pass labels `Frist`, `Double`, `Trible`. Preserve original spellings while mapping them to normalized labels like first/double/triple for display or analysis.

6. Do not assume every classical family has import audio tracks. In this template, only strings have mono audio tracks; woodwinds and brass are represented by stereo main auxes, and percussion/piano are routed placeholders.

7. Effects should support global orchestral ambience. `Reverb_ER` and `Reverb_Tail` are not instrument-specific returns; they feed the full mastering path and should be represented as global ambience returns.

8. Plug-in analysis must account for ESI limitations. The audio-track section confirms Pro-Q 3 on nine mono string tracks, while the two IR1 instances are only visible in the global plug-in summary. MixPrep should keep both session-level and track-level plug-in inventories without forcing a false per-track assignment.
