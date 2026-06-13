# Pop Template Analysis

Source data:

- `/tmp/ptsl_local.json` - 90-track `GetTrackList` capture.
- `/tmp/ptsl_routing.json` - 84-track main output `signalpath_id` capture.
- `/tmp/ptsl_esi_full.txt` - `ExportSessionInfoAsText`, including session settings and plug-in listing.

## Confirmed Track Inventory

The template contains 90 tracks:

| Track type | Format | Count | Meaning in this template |
| --- | --- | ---: | --- |
| `TType_Audio` | `TFormat_Mono` | 36 | Main mono import targets: close mics, mono instruments, mono vocals, string spot lines |
| `TType_Audio` | `TFormat_Stereo` | 4 | Stereo import targets: OH, Room, Piano 1, AGTA 1 |
| `TType_Aux` | `TFormat_Mono` | 2 | Mono drum buses: `KK_Bus`, `SN_Bus` |
| `TType_Aux` | `TFormat_Stereo` | 26 | Stereo submix, reverb, delay, instrument/vocal stem, mastering aux tracks |
| `TType_BasicFolder` | `TFormat_None` | 6 | Pure organization folders, not audio-routing folders |
| `TType_RoutingFolder` | `TFormat_Stereo` | 14 | Folder tracks that can participate in stereo routing/submix structure |
| `TType_RoutingFolder` | `TFormat_Mono` | 1 | `LV`, intentionally mono lead-vocal routing folder |
| `TType_Master` | `TFormat_Stereo` | 1 | Final master output track |

All tracks are `TTimebase_Samples`. Track heights are `THeight_Medium`. The captured attributes show no clips and all tracks inactive/hidden/selected states are `TAState_None`, which matches a clean template prepared for import.

## Top-Level Architecture

Observed top-level tracks:

| Area | Type | Format | Role |
| --- | --- | --- | --- |
| `Drum` | Routing folder | Stereo | Drum import and drum sub-routing container |
| `Bass` | Basic folder | None | Bass organization only |
| `Piano` | Basic folder | None | Piano organization only |
| `Orch` | Routing folder | Stereo | Orchestral routing container |
| `AGTA` | Basic folder | None | Acoustic guitar organization |
| `EGTA` | Basic folder | None | Electric guitar organization plus rhythm guitar aux |
| `PAD` | Routing folder | Stereo | Empty future import/routing reserve |
| `FX` | Routing folder | Stereo | Empty future import/routing reserve |
| `R&H` | Routing folder | Stereo | Empty future import/routing reserve |
| `Other` | Routing folder | Stereo | Empty future import/routing reserve |
| `BV` | Routing folder | Stereo | Backing vocal routing container |
| `LV` | Routing folder | Mono | Lead vocal segmented by song section |
| `Reverb` | Basic folder | None | Effect-return organization |
| `Delay` | Basic folder | None | Delay-return organization |
| `INS` | Aux | Stereo | Instrument stem/submix aux |
| `VOC` | Aux | Stereo | Vocal stem/submix aux |
| `Mastering` | Aux | Stereo | Pre-master/mastering chain aux |
| `Master 1` | Master | Stereo | Final master output |

Critical implementation point for MixPrep: folder membership is not enough to model the session. `TType_RoutingFolder` and `TType_Aux` tracks represent routing surfaces prepared before import; `TType_BasicFolder` tracks are organizational and should not be treated as audio buses.

## Measured Routing Architecture

`/tmp/ptsl_routing.json` contains 84 routed tracks and 15 unique main output signal paths. The six `TType_BasicFolder` tracks (`Bass`, `Piano`, `AGTA`, `EGTA`, `Reverb`, `Delay`) do not appear in the routing capture, which is expected because they are organizational folders rather than audio-routing surfaces.

The signal path names below are inferred from the tracks feeding each `output_signalpath_id`, then cross-checked against track type, format, parent folder, and bus-like track names. The IDs are the measured PTSL values.

| Signal path ID | Inferred bus/output | Format implied by senders | Tracks routed to this path | Meaning |
| --- | --- | --- | --- | --- |
| `0x3000009d` | Main Output / monitor path | Stereo | `Mastering`, `Master 1` | Final physical or monitor output. Both the pre-master aux and the master fader target this path. |
| `0x300000a0` | `Drum` bus input | Stereo | `OH`, `KK_Bus`, `SN_Bus`, `T1`, `T2`, `T3`, `HH`, `Ride`, `Crush`, `Room`, `SN_Tail`, `Drum_Room` | Main drum submix. Close/spot drum sources, kick/snare mono buses, drum room source, and drum reverbs feed here. |
| `0x300000a1` | `Strings` bus input | Stereo | `First`, `Double`, `Trible`, `Strings_ER`, `Strings_Tail` | String stack groups plus string reverbs feed the string parent. |
| `0x300000a2` | `BV` bus input | Mono-to-stereo vocal folder input | `BV 1`, `BV 2`, `BV 3`, `BV 4` | Backing vocal import tracks feed the `BV` routing folder. |
| `0x300000a6` | `LV` bus input | Mono | `LV_Verse`, `LV_Chorus` | Lead vocal section tracks feed the mono `LV` routing folder. |
| `0x300000aa` | `INS` stem input | Stereo | `Drum`, `Bass 1`, `Piano 1`, `Orch`, `AGTA 1`, `AGTA_Solo`, `RythGTA_Bus`, `EGTA_Solo`, `PAD`, `FX`, `R&H`, `Other`, `BV`, `Piano_Room`, `Piano_Hall`, `AGTA_Plate`, `EGTA_Reverb`, `Effect_Space`, `Effect_Hall`, `EGTA_Delay` | Main instrument/music stem. The measured data also routes `BV` here, despite the vocal-style name. |
| `0x300000ab` | `VOC` stem input | Stereo | `LV`, `Vocal_Hall`, `Vocal_Plate`, `Vocal_Room`, `Vocal_TapeDelay`, `Vocal_Pingpang` | Lead vocal folder plus vocal reverbs/delays feed the vocal stem. |
| `0x300000ac` | `SN_Bus` input | Mono | `SN_TOP`, `SN_BOTTOM` | Snare close mics feed the mono snare bus. |
| `0x300000ad` | `KK_Bus` input | Mono | `KK_IN`, `KK_OUT` | Kick close mics feed the mono kick bus. |
| `0x300000ae` | `RythGTA_Bus` input | Stereo | `EGTA_RythL`, `EGTA_RythR` | Electric rhythm guitar left/right tracks feed the stereo rhythm guitar bus. |
| `0x300000b3` | `First` string-pass bus input | Stereo | `Main 1`, `Amb 1`, `V1 1`, `V2 1`, `VA 1`, `VC 1`, `DB 1` | First string pass: close/main, ambience, and mono string sections feed the `First` routing folder. |
| `0x300000b4` | `Double` string-pass bus input | Stereo | `Main 2`, `Amb 2`, `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2` | Second string pass feeds the `Double` routing folder. |
| `0x300000b5` | `Trible` string-pass bus input | Stereo | `Main 3`, `Amb 3`, `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3` | Third string pass feeds the `Trible` routing folder, spelled as captured. |
| `0x300000b6` | `Orch` bus input | Stereo | `Strings`, `Brass`, `WW`, `Prec` | Strings and reserved orchestral routing folders feed the orchestral parent. |
| `0x300000bb` | `Mastering` input | Stereo | `INS`, `VOC` | Instrument and vocal stems feed the mastering aux. |

Measured final stem path:

`source tracks -> section bus/folder -> INS or VOC -> Mastering -> Main Output`

### Drums

The drum section has three measured internal buses:

| Source tracks | Output signal path | Inferred destination |
| --- | --- | --- |
| `KK_IN`, `KK_OUT` | `0x300000ad` | `KK_Bus` mono aux |
| `SN_TOP`, `SN_BOTTOM` | `0x300000ac` | `SN_Bus` mono aux |
| `OH`, `Room`, `T1`, `T2`, `T3`, `HH`, `Ride`, `Crush`, `KK_Bus`, `SN_Bus`, `SN_Tail`, `Drum_Room` | `0x300000a0` | `Drum` stereo routing folder |

The measured parent flow is `Drum -> 0x300000aa -> INS`. Drum-specific reverbs (`SN_Tail`, `Drum_Room`) return to the drum bus rather than directly to the stem.

### Bass, Piano, And Guitars

| Area | Measured route | Interpretation |
| --- | --- | --- |
| Bass | `Bass 1 -> 0x300000aa -> INS` | The `Bass` basic folder is organizational only. |
| Piano | `Piano 1`, `Piano_Room`, `Piano_Hall -> 0x300000aa -> INS` | Piano source and piano reverb returns feed the instrument stem directly. |
| Acoustic guitar | `AGTA 1`, `AGTA_Solo`, `AGTA_Plate -> 0x300000aa -> INS` | Acoustic guitar source and plate return feed the instrument stem. |
| Electric rhythm guitar | `EGTA_RythL`, `EGTA_RythR -> 0x300000ae -> RythGTA_Bus -> 0x300000aa -> INS` | Left/right rhythm guitars are consolidated through a stereo aux. |
| Electric solo/effects | `EGTA_Solo`, `EGTA_Reverb`, `EGTA_Delay -> 0x300000aa -> INS` | Solo source and guitar effect returns feed the instrument stem directly. |

### Orchestral And Strings

The orchestral route is now confirmed as nested routing folders:

`string sources -> First/Double/Trible -> Strings -> Orch -> INS`

| Group | Source tracks routed to group input | Group output |
| --- | --- | --- |
| `First` | `Main 1`, `Amb 1`, `V1 1`, `V2 1`, `VA 1`, `VC 1`, `DB 1` -> `0x300000b3` | `First -> 0x300000a1 -> Strings` |
| `Double` | `Main 2`, `Amb 2`, `V1 2`, `V2 2`, `VA 2`, `VC 2`, `DB 2` -> `0x300000b4` | `Double -> 0x300000a1 -> Strings` |
| `Trible` | `Main 3`, `Amb 3`, `V1 3`, `V2 3`, `VA 3`, `VC 3`, `DB 3` -> `0x300000b5` | `Trible -> 0x300000a1 -> Strings` |
| `Strings` | `First`, `Double`, `Trible`, `Strings_ER`, `Strings_Tail` -> `0x300000a1` | `Strings -> 0x300000b6 -> Orch` |
| `Orch` | `Strings`, `Brass`, `WW`, `Prec` -> `0x300000b6` | `Orch -> 0x300000aa -> INS` |

`Brass`, `WW`, and `Prec` are empty/reserved stereo routing folders, but their measured output confirms they are prepared as children of the orchestral bus.

### Reserved Future Import Groups

`PAD`, `FX`, `R&H`, and `Other` are empty stereo routing folders with measured output `0x300000aa`, so they are pre-routed into `INS`. They are valid future import destinations, not unused noise.

### Vocals

| Vocal area | Measured route | Interpretation |
| --- | --- | --- |
| Backing vocals | `BV 1` through `BV 4 -> 0x300000a2 -> BV -> 0x300000aa -> INS` | `BV` is a stereo routing folder with four mono inputs. The measured folder output is `INS`, not `VOC`. |
| Lead vocals | `LV_Verse`, `LV_Chorus -> 0x300000a6 -> LV -> 0x300000ab -> VOC` | `LV` is a mono routing folder feeding the vocal stem. |
| Vocal effects | `Vocal_Hall`, `Vocal_Plate`, `Vocal_Room`, `Vocal_TapeDelay`, `Vocal_Pingpang -> 0x300000ab -> VOC` | Vocal reverbs and delays return to the vocal stem. |

Important user-confirmed convention: `LV_Verse` and `LV_Chorus` are section splits, not doubled lead-vocal layers. MixPrep should model these as arrangement-section destinations under one mono lead-vocal route.

## Plug-in Inventory

Session settings from `ExportSessionInfoAsText`: 48 kHz, 24-bit, start timecode `00:00:00:00.00`, 30 Frame timecode, 40 audio tracks, no audio clips, and no audio files.

Complete plug-in listing:

| Manufacturer | Plug-in | Version | Format | Stems | Instances |
| --- | --- | --- | --- | --- | --- |
| Avid | Time Adjuster | 25.12.1d133 | AAX Native | Mono / Mono | 4 active |
| BABY Audio | Comeback Kid | 1.6 | AAX Native | Stereo / Stereo | 1 active, 1 bypassed |
| FabFilter | FabFilter Pro-L 2 | 2.24 | AAX Native | Stereo / Stereo | 2 active |
| FabFilter | FabFilter Pro-Q 3 | 3.27 | AAX Native | Stereo / Stereo | 1 active |
| FabFilter | FabFilter Pro-Q 3 | 3.27 | AAX Native | Mono / Mono | 13 active |
| FabFilter | FabFilter Pro-Q 4 | 4.02 | AAX Native | Stereo / Stereo | 2 active |
| FabFilter | FabFilter Pro-Q 4 | 4.02 | AAX Native | Mono / Mono | 2 active |
| Native Instruments | Raum | 1.3.3 (R22), Copyright © 2024 | AAX Native | Stereo / Stereo | 2 active, 1 bypassed |
| Plugin Alliance | bx_console SSL 4000 E | v1.7.1 | AAX Native | Mono / Mono | 7 active |
| Plugin Alliance | bx_delay2500 | v1.8.1 | AAX Native | Stereo / Stereo | 1 bypassed |
| SIR Audio Tools | StandardCLIP | 1.0.0 | AAX Native | Mono / Mono | 2 active |
| SIR Audio Tools | StandardCLIP | 1.0.0 | AAX Native | Stereo / Stereo | 1 active |
| Universal Audio | UAD Hits Chamb | 101 | AAX Native | Stereo / Stereo | 1 inactive |
| Universal Audio | UAD EMT 140 | 110 | AAX Native | Stereo / Stereo | 2 active, 1 inactive |
| Universal Audio | UAD UA 1176 Rev A | 104 | AAX Native | Mono / Mono | 2 active |
| Universal Audio | UAD Lexicon 480L | 100 | AAX Native | Stereo / Stereo | 1 inactive |
| Universal Audio (UADx) | UADx LA-3A Compressor | 1123 | AAX Native | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | UADx Pultec EQP-1A EQ | 1279 | AAX Native | Stereo / Stereo | 2 active |
| Universal Audio (UADx) | UADx Pultec EQP-1A EQ | 1279 | AAX Native | Mono / Mono | 1 active |
| Universal Audio (UADx) | UADx Pultec HLF-3C EQ | 1293 | AAX Native | Stereo / Stereo | 1 inactive |
| Universal Audio (UADx) | UADx Pultec HLF-3C EQ | 1293 | AAX Native | Mono / Mono | 1 inactive |
| Universal Audio (UADx) | UADx Pultec MEQ-5 EQ | 1281 | AAX Native | Stereo / Stereo | 2 active |
| Universal Audio (UADx) | UADx Pultec MEQ-5 EQ | 1281 | AAX Native | Mono / Mono | 1 active |
| Universal Audio (UADx) | API 2500 | 1615 | AAX Native | Stereo / Stereo | 2 active |
| Universal Audio (UADx) | SSL G Bus | 479 | AAX Native | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | UADx Pure Plate Reverb | 1604 | AAX Native | Stereo / Stereo | 1 bypassed |
| Universal Audio (UADx) | UADx Sound City Studios | 821 | AAX Native | Stereo / Stereo | 1 active |
| Universal Audio (UADx) | Ocean Way | 80 | AAX Native | Stereo / Stereo | 2 active |
| Valhalla DSP, LLC | ValhallaDelay | 2.5.2 | AAX Native | Stereo / Stereo | 1 bypassed |
| Valhalla DSP, LLC | ValhallaPlate | 1.6.8 | AAX Native | Stereo / Stereo | 1 bypassed |
| Valhalla DSP, LLC | ValhallaVintageVerb | 4.0.5 | AAX Native | Stereo / Stereo | 1 bypassed |
| Waves Audio | CLA EchoSphere | 16.0.119.120 | AAX Native | Stereo / Stereo | 1 active |
| Waves Audio | CLA Epic | 16.0.119.120 | AAX Native | Stereo / Stereo | 1 active |
| Waves Audio | IR1 full | 16.0.119.120 | AAX Native | Stereo / Stereo | 3 active |
| Waves Audio | L4 Ultramaximizer | 16.3.70.120 | AAX Native | Stereo / Stereo | 3 active |

Track-level audio-track plug-ins captured in the ESI:

| Tracks | Plug-ins |
| --- | --- |
| `OH` | FabFilter Pro-Q 3 (stereo) |
| `KK_IN`, `KK_OUT`, `SN_TOP`, `SN_BOTTOM` | Time Adjuster (mono), bx_console SSL 4000 E (mono) |
| `T1`, `T2`, `T3` | bx_console SSL 4000 E (mono) |
| `HH`, `Ride`, `Crush`, `Bass 1`, `V1 1`, `V2 1`, `VA 1`, `V1 2`, `V2 2`, `VA 2`, `V1 3`, `V2 3`, `VA 3` | FabFilter Pro-Q 3 (mono) |
| `Room` | UADx API 2500 Bus Compressor (stereo) |
| `AGTA 1` | UADx Pultec HLF-3C EQ (stereo), UADx Pultec EQP-1A EQ (stereo), UADx Pultec MEQ-5 EQ (stereo) |
| `AGTA_Solo` | UADx Pultec HLF-3C EQ (mono), UADx Pultec EQP-1A EQ (mono), UADx Pultec MEQ-5 EQ (mono) |
| `EGTA_RythL`, `EGTA_RythR` | UAD UA 1176 Rev A (mono) |
| `LV_Verse`, `LV_Chorus` | FabFilter Pro-Q 4 (mono) |
| `Piano 1`, `VC 1`, `DB 1`, `VC 2`, `DB 2`, `VC 3`, `DB 3`, `EGTA_Solo`, `BV 1`, `BV 2`, `BV 3`, `BV 4` | No plug-ins listed on the audio track entry |

## Color Coding

The color system is strongly type-oriented, with folder colors adding semantic category labels.

| Color | Used by | Meaning |
| --- | --- | --- |
| `#ff13355f` | All audio tracks | Universal import/audio target color, independent of instrument |
| `#ff324a0c` | All aux tracks except `Mastering` | General bus/aux/effect-return color |
| `#ff7a000b` | `Mastering` aux | Pre-master/mastering path |
| `#ff47000b` | `Master 1` master | Final master output |
| `#ff2c00fc` | `Drum` | Drum group |
| `#ff14005f` | `Bass` | Bass group |
| `#ff18800c` | `Piano`, `FX` | Piano group and FX reserve share color |
| `#ffbf00fc` | `Orch` | Orchestral parent group |
| `#ffc0c514` | `Strings` | Strings parent group |
| `#ff1969a4` | `First`, `Double`, `Trible` | String stack pass groups |
| `#ff7b0066` | `Brass` | Brass reserved group |
| `#ff89c511` | `WW`, `AGTA` | Woodwind/acoustic group color |
| `#ff21005f` | `Prec` | Percussion reserved group |
| `#ff7b510d` | `EGTA` | Electric guitar group |
| `#ff27c1fd` | `PAD` | PAD reserve |
| `#ffbd0054` | `R&H` | R&H reserve |
| `#ffbd520e` | `Other` | Other reserve |
| `#ff1a8c7e` | `BV` | Backing vocal group |
| `#ff7a120b` | `LV` | Lead vocal group |
| `#ff1c4afc` | `Reverb`, `Delay` | Effect-return organization folders |

Implementation implication: colors are useful for classifying folders and special buses, but audio and aux tracks use uniform colors. Classification should combine name, type, format, parent folder, and color rather than color alone.
