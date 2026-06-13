# MixPrep Development Plan

## Current Direction Override

Stage 0 PTSL validation changed the near-term implementation direction. `CId_CreateSignalPath` is not usable for creating Bus paths in the verified Pro Tools/PTSL environment, so MixPrep v1 must not build mix templates from scratch. The active implementation plan is now template-backed:

- ship/configure three `.ptx` templates: `流行立体声混音模板.ptx`, `古典立体声混音模板.ptx`, `杜比全景声混音模板.ptx`
- create a new session with `CId_CreateSession` and `create_from_template`, or open a template with `CId_OpenSession` for inspection
- read existing template routing with `CId_GetTrackList` and `CId_GetTrackMainOutputAssignments`
- create import tracks with verified `CId_CreateNewTracks`, route them to existing template Bus paths, then import audio with `CId_ImportAudioToClipList` and spot clips to targets
- verified SDK limitations: PTSL currently exposes no usable pan-write command, and `CId_CreateNewTracks` cannot assign a track to an existing Basic/ Routing Folder parent even when using `insertion_point_track_name`; both need a future UI/AX execution layer or another Pro Tools automation surface

See `docs/development_plan.md` for the current detailed PTSL plan.

MixPrep is a Python CLI for macOS that automates Pro Tools mix preparation through the Avid Pro Tools Scripting SDK. The project should start with reliable local automation primitives, then layer higher-level preparation workflows, then add heavier media operations and AI-assisted classification once the core command surface is stable.

## Assumptions

- Target platform: macOS with a supported Pro Tools version and the Avid Pro Tools Scripting SDK installed.
- Primary interface: Python CLI with configuration files for repeatable studio templates and naming conventions.
- Initial users: audio engineers preparing music sessions for mixing, stem delivery, or archive cleanup.
- AI instrument recognition can begin as an optional local or API-backed module and should not block deterministic session automation.
- Estimates include implementation, focused tests, documentation, and basic manual validation in Pro Tools.

## Phase 1: Foundation, SDK Connectivity, and CLI Skeleton

**Goal:** Establish a reliable Python project structure, connect to Pro Tools through the Scripting SDK, and provide safe read-only inspection commands before destructive automation is introduced.

**Estimated effort:** 48 hours

| Task | Hours |
| --- | ---: |
| Define project structure, packaging, dependency management, linting, formatting, and test runner | 5 |
| Research and document Avid Pro Tools Scripting SDK setup, permissions, macOS automation requirements, and supported Pro Tools versions | 5 |
| Implement SDK connection layer with session availability checks, timeout handling, and actionable error messages | 8 |
| Build CLI framework with command groups, global options, dry-run mode, verbose logging, and JSON output support | 7 |
| Implement session inspection commands for tracks, clips, routing state, colors, audio files, and session metadata | 8 |
| Add configuration loading for naming rules, color maps, routing templates, and export presets | 5 |
| Create first integration validation checklist for a real Pro Tools session | 4 |
| Write README quickstart, local development setup, and troubleshooting notes | 4 |
| Add baseline unit tests for config parsing, CLI behavior, and SDK adapter error paths | 2 |

**Deliverables:**

- Installable Python package with a `mixprep` CLI.
- SDK adapter abstraction for Pro Tools scripting calls.
- Read-only commands that can inspect a live session.
- Initial documentation for environment setup and manual validation.

**Exit criteria:**

- `mixprep session inspect` can connect to Pro Tools and list useful session state.
- The CLI handles missing Pro Tools, missing SDK permissions, and unavailable sessions cleanly.
- Project can be installed and tested by another developer on macOS.

## Phase 2: Track Classification, Renaming, Color Coding, and Routing

**Goal:** Implement the core deterministic mix-prep operations engineers expect to run repeatedly across sessions.

**Estimated effort:** 74 hours

| Task | Hours |
| --- | ---: |
| Design normalized internal models for tracks, clips, channel formats, routing targets, and operation plans | 7 |
| Implement rule-based track classification from names, comments, channel format, clip names, and folder position | 8 |
| Build track renaming engine with templates, sequence numbers, collision handling, and dry-run previews | 10 |
| Implement color coding rules by instrument group, track type, folder, and user-defined overrides | 8 |
| Implement routing and bus assignment commands for outputs, sends, aux groups, folders, and VCA-style workflows where supported | 14 |
| Add preview and confirmation flow for mutating commands, including before/after operation tables | 7 |
| Add rollback-friendly operation logs that record intended changes and SDK responses | 5 |
| Create reusable studio preset examples for common music mix templates | 5 |
| Add unit tests for rule matching, rename collisions, color maps, routing plans, and dry-run output | 7 |
| Validate workflows against two representative Pro Tools sessions | 3 |

**Deliverables:**

- `mixprep tracks rename`
- `mixprep tracks color`
- `mixprep routing apply`
- Preset-driven operation planning with dry-run support.
- Tests covering non-Pro Tools business logic.

**Exit criteria:**

- A user can apply naming, colors, and routing from a config file with a reviewable dry run.
- Operations are idempotent enough to rerun safely on the same session.
- Rule conflicts and ambiguous matches are reported instead of silently applying risky changes.

## Phase 3: Audio Import, Organization, Stereo-to-Mono Conversion, and Strip Silence

**Goal:** Add media-management and cleanup workflows that prepare raw audio files and session clips for mixing.

**Estimated effort:** 88 hours

| Task | Hours |
| --- | ---: |
| Design audio file inventory model for source paths, target session folders, naming normalization, sample rate, bit depth, and channel count | 7 |
| Implement audio import planning with duplicate detection, folder organization, and target track assignment rules | 10 |
| Implement Pro Tools audio import command using SDK-supported import operations and clear fallback guidance for unsupported cases | 10 |
| Add filesystem organization commands for copied, linked, missing, and relink-needed audio assets | 8 |
| Implement stereo-to-mono conversion workflow planning, including track eligibility checks and naming for split mono outputs | 9 |
| Integrate a conversion backend for offline stereo-to-mono file generation where needed, preserving metadata where practical | 10 |
| Implement strip-silence command wrapper using SDK-supported edit operations or macro-safe SDK sequences | 12 |
| Add configurable strip-silence presets for drums, vocals, guitars, FX, and conservative cleanup | 5 |
| Add safeguards for destructive clip edits, including required dry-run preview, selection validation, and optional duplicate playlist/session copy guidance | 6 |
| Add focused tests for import planning, file organization, duplicate handling, conversion naming, and strip-silence preset validation | 8 |
| Perform manual validation on sessions with mono, stereo, multichannel, missing, and duplicate audio files | 3 |

**Deliverables:**

- `mixprep audio import`
- `mixprep audio organize`
- `mixprep audio split-mono`
- `mixprep clips strip-silence`
- Conservative safeguards around destructive edits.

**Exit criteria:**

- Users can import and organize external audio into a predictable Pro Tools session structure.
- Stereo-to-mono operations preserve source identity and produce clear, mix-ready track/file names.
- Strip-silence workflows are configurable and require explicit user intent before modifying clips.

## Phase 4: Batch Stem Bounce, Export, and End-to-End Prep Workflows

**Goal:** Combine individual operations into repeatable production workflows and add reliable stem/export automation.

**Estimated effort:** 82 hours

| Task | Hours |
| --- | ---: |
| Design workflow runner for ordered steps, dependencies, stop-on-error behavior, resumability, and operation summaries | 9 |
| Implement batch stem bounce/export presets for track groups, folders, buses, selected tracks, and full-session deliverables | 14 |
| Add export naming templates with song, date, version, sample rate, bit depth, stem group, and revision fields | 7 |
| Implement bounce range validation using session start/end, markers, selections, memory locations, or explicit timecode ranges | 8 |
| Add post-export verification for expected files, duration, channel count, sample rate, and naming compliance | 8 |
| Build combined commands such as `mixprep prepare`, `mixprep export stems`, and `mixprep validate` | 10 |
| Add structured reports in Markdown and JSON for applied changes, warnings, skipped items, and exported files | 6 |
| Add project-level config examples for common workflows: mix prep, vocal edit prep, stem delivery, and archive prep | 5 |
| Improve logging, diagnostics, and user-facing error messages based on earlier manual testing | 5 |
| Add integration-style tests around workflow planning and export verification using mocked SDK responses | 7 |
| Manual validation with at least three real-world session layouts | 3 |

**Deliverables:**

- Workflow runner for multi-step mix preparation.
- Batch stem bounce/export commands.
- Validation and reporting artifacts for client/studio handoff.

**Exit criteria:**

- A user can run one command to apply a configured prep workflow and receive a clear report.
- Stem export validates output files and flags missing or mismatched deliverables.
- Workflow failures stop at predictable boundaries and provide enough context to recover manually.

## Phase 5: AI Instrument Recognition, Polish, Distribution, and Beta Readiness

**Goal:** Add optional AI-assisted recognition, polish the user experience, and prepare MixPrep for beta usage by engineers outside the original development environment.

**Estimated effort:** 96 hours

| Task | Hours |
| --- | ---: |
| Define AI recognition scope, confidence thresholds, fallback behavior, privacy expectations, and supported providers or local models | 8 |
| Build feature extraction pipeline from track names, clip names, file names, comments, routing hints, and optional audio analysis | 10 |
| Implement AI instrument recognition interface with pluggable providers and deterministic rule-based fallback | 14 |
| Add review workflow for AI suggestions before applying rename, color, or routing changes | 8 |
| Evaluate recognition quality against representative labeled sessions and tune prompts/rules/confidence thresholds | 12 |
| Add caching and redaction controls so repeated classification is fast and sensitive project data is handled intentionally | 7 |
| Harden CLI UX with clearer progress output, config validation, shell completion, and consistent exit codes | 8 |
| Package release artifacts with versioning, changelog, installation docs, and macOS permission checklist | 8 |
| Expand documentation with command reference, config reference, examples, troubleshooting, and known SDK limitations | 8 |
| Create beta test protocol, feedback template, and issue triage labels | 4 |
| Run beta-readiness testing across fresh install, existing install, missing SDK, missing Pro Tools, and sample sessions | 6 |
| Reserve stabilization buffer for SDK edge cases and beta feedback fixes | 3 |

**Deliverables:**

- `mixprep recognize instruments`
- Optional AI-backed classification with reviewable suggestions.
- Beta-quality docs, packaging, and test protocol.

**Exit criteria:**

- AI suggestions improve preparation speed without automatically making risky changes.
- Installation and SDK setup are documented well enough for beta users.
- Core workflows are stable across multiple real sessions and failure modes.

## Overall Estimate

| Phase | Hours |
| --- | ---: |
| Phase 1: Foundation, SDK Connectivity, and CLI Skeleton | 48 |
| Phase 2: Track Classification, Renaming, Color Coding, and Routing | 74 |
| Phase 3: Audio Import, Organization, Stereo-to-Mono Conversion, and Strip Silence | 88 |
| Phase 4: Batch Stem Bounce, Export, and End-to-End Prep Workflows | 82 |
| Phase 5: AI Instrument Recognition, Polish, Distribution, and Beta Readiness | 96 |
| **Total** | **388** |

## Recommended Milestones

- **MVP 1:** End of Phase 1. Read-only Pro Tools session inspection works reliably.
- **MVP 2:** End of Phase 2. Deterministic track prep is usable on real sessions.
- **Private Alpha:** End of Phase 3. Core prep plus audio organization is available with safeguards.
- **Studio Alpha:** End of Phase 4. End-to-end preparation and stem export workflows are testable.
- **Beta:** End of Phase 5. AI recognition, packaging, docs, and beta feedback loop are ready.

## Key Risks and Mitigations

- **SDK coverage gaps:** Some desired Pro Tools operations may not be exposed directly by the Scripting SDK. Mitigate by isolating SDK calls behind adapters, documenting unsupported actions, and providing safe manual fallback workflows.
- **Destructive edit risk:** Rename, routing, strip-silence, and conversion operations can damage session state if applied incorrectly. Mitigate with dry-run previews, explicit confirmation, operation logs, and conservative defaults.
- **Session variability:** Studios use different templates, naming conventions, routing layouts, and folder structures. Mitigate with configuration-driven rules, presets, and clear conflict reporting.
- **AI misclassification:** Instrument recognition can be wrong, especially from poor file names or sparse metadata. Mitigate with confidence thresholds, review-before-apply behavior, deterministic fallbacks, and labeled evaluation sessions.
- **macOS automation permissions:** Pro Tools scripting and filesystem access may fail because of privacy or automation settings. Mitigate with setup checks, targeted diagnostics, and a dedicated troubleshooting guide.

## Suggested Technical Architecture

- **CLI layer:** Command parsing, validation, output formatting, confirmations, and exit codes.
- **Core planning layer:** Pure Python operation planners for renaming, coloring, routing, imports, exports, and recognition suggestions.
- **SDK adapter layer:** Thin wrapper around Avid Pro Tools Scripting SDK calls with typed responses and normalized errors.
- **Media layer:** Audio inventory, metadata probing, conversion backend, and file organization.
- **Config layer:** Project presets, validation schemas, defaults, and examples.
- **Reporting layer:** Markdown and JSON reports for dry runs, applied changes, exports, warnings, and failures.
- **AI layer:** Optional instrument recognition providers with caching, redaction, confidence scoring, and reviewable suggestions.

## Immediate Next Steps

1. Confirm the exact Avid Pro Tools Scripting SDK APIs available for the target Pro Tools version.
2. Scaffold the Python package and CLI entry point.
3. Implement read-only session inspection before any mutating command.
4. Build fixture-based tests for config parsing and operation planning.
5. Create one small Pro Tools test session that can be reused for manual validation.
