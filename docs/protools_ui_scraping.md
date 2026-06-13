# Pro Tools UI Scraping Notes

MixPrep uses PTSL as the primary automation surface, but the current generated PTSL proto does not expose every template fact we need. In particular, template indexing can read track names, track types, formats, folder parents, and main output signal path IDs, but it cannot currently read track main input assignments or Dolby Atmos object assignment state.

UI scraping is therefore a supplement, not a replacement. Keep PTSL-sourced and UI-sourced fields separate in every index so automation continues to rely on stable signal path IDs where they exist.

## Fields To Capture

For each visible track row in the Pro Tools Edit window:

| Field | Source | Notes |
| --- | --- | --- |
| `track` | Track header text | Match against PTSL `name` when merging. |
| `ui_track_type` | Track header / accessibility tree | Optional; PTSL type is the canonical value when available. |
| `ui_folder_state` | Track header / track list | `open` or `closed` when Pro Tools exposes folder state. A closed folder is a coverage risk for child rows. |
| `ui_main_input` | Audio I/O input selector | Accessibility id observed as `inpt`. |
| `ui_main_output` | Audio I/O output selector | Accessibility id observed as `opna`; PTSL output signal path ID remains canonical. |
| `ui_object_assignment` | Edit window `OBJECT` column | Required for Atmos object detection. |
| `ui_capture_page` | Scraper bookkeeping | The UI only exposes visible rows, so full capture requires scrolling. |
| `ui_capture_confidence` | Scraper bookkeeping | Use `visible`, `partial_text_visible`, or `needs_second_pass`. |

The output-window button has also been observed near the Audio I/O area as `opnu`, but the route index should prefer the selector value and PTSL signal path IDs unless a detailed output window is explicitly needed.

## Atmos Object Rules

The Atmos template must not mark tracks as renderer objects based on name, plug-ins, or channel format alone. The only confirmed UI signal so far is the Edit window `OBJECT` column.

Classify the row as:

| Classification | Rule |
| --- | --- |
| `renderer_bed_route` | `ui_object_assignment` is exactly `no object`, and the main output appears to be a bed path. |
| `renderer_object_candidate` | `ui_object_assignment` contains any non-empty value other than `no object`. Store the raw text exactly. |
| `unknown_until_object_column_read` | The row is known from PTSL or partly visible, but the object column was not captured clearly enough. |
| `not_template_evidence` | The row is a generated MixPrep test/import track rather than part of the original template. |

The first visible Atmos capture showed the `OBJECT` column and several visible return/delay tracks with `no object`. That supports the current implementation decision: the first Atmos preset should route into the template bed path and should not create Renderer Object assignments until a full UI pass or future PTSL command proves the object configuration.

## Capture Workflow

1. Open the template or a copy of the template in Pro Tools.
2. Do not save changes during inspection.
3. Make the Edit window show the `I/O` and `OBJECT` columns.
4. Capture the visible rows.
5. Scroll the track area one page at a time and repeat until all tracks are covered.
6. Merge the UI fields into the matching `testing/template_index_*.json` data by track name, leaving PTSL fields unchanged.
7. Treat PTSL as the coverage baseline. After merge, inspect `ui_merge.missing_ui_tracks`; any non-empty list means the UI crawl did not verify every template row.

## Folded Track Coverage

Folded folders are the main failure mode for UI scraping. MixPrep should never infer that a track has no object assignment simply because it was hidden behind a closed folder. The crawler records folder state when Pro Tools exposes names such as `Closed. Strings_Bed - Routing Folder Track`.

Merge output reports:

| Field | Meaning |
| --- | --- |
| `ui_merge.closed_folders` | Folder tracks observed as closed during capture. |
| `ui_merge.missing_ui_tracks` | Tracks present in the PTSL full index but not matched by the UI capture. |
| `ui_merge.ui_coverage_complete` | `true` only when every PTSL track has a matching UI observation. |

Tracks missing from the UI capture are marked with `ui_capture_status: missing_from_ui_capture` and `ui_object_assignment_confidence: missing_from_ui_capture`. They require another pass after scrolling or expanding folders in a copied session.

For Atmos, record the exact raw object text even when it looks like a number or short label. Do not normalize object labels until we know whether Pro Tools is showing object IDs, object names, or renderer path names.

## Current Limitation

The current Computer Use capture is useful for manual verification, but it is not yet a fully automated exporter. The next implementation step is a small crawler that can persist each visible accessibility tree page, normalize visible track rows, and write a JSON merge file such as `testing/template_index_atmos_ui.json`.

`testing/parse_protools_ui_dump.py` is the first offline helper for this path. It can parse a saved accessibility tree or OCR text dump into per-track UI observations, but it should be treated as a normalizer for captured text rather than a complete Pro Tools crawler.

The merge layer now lives in `mixprep.template_index` and is exposed as:

```bash
mixprep preset dump-ui --window-name Edit --scope track-headers --label atmos --output testing/protools_ui_ax_dump_atmos_page1.txt --parsed-output testing/atmos_ui_ax_capture_page1.json
mixprep preset ax-dump --window-name Edit --label atmos --expand-closed-folders --output testing/atmos_swift_ax_capture.json
mixprep preset crawl-ui --window-name Edit --expected-index testing/template_index_atmos_outside_sandbox.json --label atmos --output testing/atmos_ui_crawl.json
mixprep preset parse-ui-dump page-1.txt page-2.txt --label atmos --output testing/template_index_atmos_ui_capture.json
mixprep preset merge-ui testing/template_index_atmos.json testing/atmos_ui_template_verification.json --output testing/template_index_atmos_ui_merged.json
mixprep preset plan-imports testing/template_index_atmos_ui_merged.json /path/to/Kick.wav /path/to/LeadVox.wav --output testing/atmos_import_plan.json
```

`dump-ui` performs a read-only macOS Accessibility capture of the Pro Tools window. It does not click, scroll, save, or issue PTSL commands. macOS must allow Accessibility access for the terminal/Codex app running MixPrep, and the Pro Tools Edit window must be visible in the current desktop space; otherwise the command fails before reading track rows. The default `track-headers` scope targets Pro Tools `LHdr` track header groups and reads only Audio I/O plus Object fields; `full-window` is available for debugging but can be slow on large sessions.

`crawl-ui` repeats the page capture, scrolls the UI viewport, dedupes tracks by name, and compares the result against an optional PTSL index supplied with `--expected-index`. It stops when all expected tracks are matched, when pages stop adding new tracks, or when `--max-pages` is reached. The output includes `coverage.missing_expected_tracks`; this is the authoritative list of tracks still not verified by UI.

Avoid using macOS Accessibility `position` on Pro Tools track-header elements. In live testing, `size` returned quickly but `position` on `LHdr` elements could hang. Prefer Computer Use visible-tree capture plus viewport scrolling for page movement, and parse saved Computer Use text dumps with `parse-ui-dump`.

For production implementation, prefer the local Swift AX helper exposed through `preset ax-dump`. It uses macOS Accessibility directly from a normal local process and does not depend on Codex Computer Use. Live testing on the Atmos template captured Pro Tools `LHdr` track headers in one pass, including `inpt`, `opna`, and `obna` fields. This is the current primary path for UI-only fields.

`--expand-closed-folders` clicks the disclosure area of closed folder rows in the Pro Tools Track List before capture, then verifies that those rows are no longer reported as `Closed.`. This is a UI view-state change only; it should still be treated as an inspection action and never followed by saving the original template during analysis. On the Atmos template, a folded `Strings_Bed` capture returned 68 headers; after automatic disclosure expansion it returned 92 headers and the merged index had complete UI coverage.

`parse-ui-dump` converts one or more saved visible-page accessibility/OCR text dumps into a UI capture JSON. Multiple pages are combined by track name, with later pages replacing earlier reads for the same track.

`merge-ui` keeps PTSL fields intact, adds UI fields only where a track name matches, infers `renderer_bed_route` from `Bed` output plus `no object`, and skips rows marked `not_template_evidence`.

`plan-imports` is still read-only. It uses the merged template index to decide whether each source file should use an existing empty Audio track or require a new Audio track routed through a candidate receiver/bus. It prefers existing template Audio tracks when channel count, role/name hints, parent folder, and route facts agree. For receiver folders, newly created tracks must feed the receiver input bus, not the receiver's own parent output. If a category only has an ordinary folder and no explicit input receiver, MixPrep falls back to the global instrumental stem (`INS`) when that bus can be inferred, or to the Atmos bed route when the template exposes bed output evidence. If neither evidence exists, the item stays unresolved and is reported for UI-assisted routing instead of guessing.

The import planner must be validated across all template families, not tuned to Atmos. Current probes:

- Pop: `testing/template_import_plan_pop_probe.json` maps typical band/vocal files onto existing template Audio tracks such as `KK_IN`, `SN_TOP`, `Bass 1`, `LV_Verse`, `AGTA 1`, and `EGTA_RythL`.
- Classical: `testing/template_import_plan_classical_probe.json` maps string-section files onto existing `V1/V2/VA/VC/DB` Audio tracks, while woodwind, brass, and piano examples create new Audio tracks routed to receiver folders such as `WW_Frist`, `BS_Frist`, and `Piano`.

This difference is intentional: the planner uses template facts and semantic evidence, not a fixed list of Atmos destinations.
