# MixPrep

English | [简体中文](README.zh-CN.md)

MixPrep is an experimental macOS app and Python toolkit for preparing Pro Tools mix sessions from raw stems. It reads a Pro Tools template, classifies audio files, builds a reviewable import plan, then applies track creation, routing, naming, color, pan, audio import, and strip-silence steps.

> Important: this project is a vibe-coding prototype. It works in the author's local Pro Tools environment, but it is still young, messy in places, and absolutely needs experienced engineers, audio post people, mixers, Swift/macOS developers, Python developers, and Pro Tools power users to help harden it.

## Platform Support

MixPrep currently supports **macOS only**. Windows is not supported.

## Template Disclaimer

The three bundled templates, `pop`, `classical`, and `atmos`, are the author's personal working templates. They represent only the author's own routing habits, naming style, and mixing preferences.

Because the available test templates and test stems are limited, MixPrep cannot guarantee perfect generality or perfect routing correctness across every studio workflow. Always review the generated Plan before importing, and always test on copied Pro Tools sessions.

For custom templates, avoid empty basic folders or empty routing folders. Each folder or routing folder should contain at least one audio track so MixPrep can read the folder structure and routing intent reliably.

## Current Status

- Built-in template modes: `pop`, `classical`, and `atmos`.
- Custom template mode can read the currently opened Pro Tools session.
- Plan review UI lets users adjust target track, folder, and route before import.
- Import flow supports Add/Copy media mode, color assignment, pan rules, and clip-level silence removal.
- macOS Accessibility automation is used where PTSL does not expose enough control.
- Feedback log export is available from the app for issue reports.

This is not production-safe yet. Always test on copies of Pro Tools sessions.

See [CHANGELOG.md](CHANGELOG.md) for release notes.

## Requirements

- macOS
- Pro Tools with PTSL / Scripting SDK support enabled
- macOS permissions for MixPrep:
  - Accessibility
  - Automation for System Events
  - Automation for Pro Tools

The release DMG is intended to be self-contained and includes the Python runtime used by MixPrep. Developers can still install from source with a local virtual environment.

## Install From Release DMG

1. Download `MixPrep-*-macOS-arm64.dmg` from GitHub Releases.
2. Open the DMG.
3. Drag `MixPrep.app` into `Applications`.
4. First launch: Control-click or right-click `MixPrep.app`, choose `Open`, then confirm `Open` in the macOS warning dialog.
5. Complete the permission guide inside MixPrep.

Current release packages are unsigned alpha builds. macOS may show a security warning. Code signing and notarization are planned future work.

If macOS still blocks the app after the right-click `Open` step, remove the download quarantine flag:

```bash
xattr -dr com.apple.quarantine /Applications/MixPrep.app
```

Only run this command for a copy of MixPrep downloaded from a source you trust, such as the official GitHub Release.

## Development Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## Build The App

Development build:

```bash
scripts/build_macos_app.sh
open build/MixPrep.app
```

Self-contained app build:

```bash
scripts/build_macos_app.sh --bundle-runtime
```

DMG package:

```bash
scripts/package_macos_dmg.sh 0.1.0-alpha
```

Generated app and release artifacts are intentionally ignored by Git.

## CLI Examples

```bash
mixprep session status
mixprep preset prepare-import --help
mixprep preset apply-import-plan --help
```

Most real workflows should go through the app because it provides the Plan review step before writing into Pro Tools.

## Repository Layout

- `apps/MixPrep/` - SwiftUI macOS app.
- `src/mixprep/` - Python planning, classification, PTSL, and Pro Tools automation code.
- `presets/` - rule and template preset config.
- `templates/` - bundled Pro Tools template sessions.
- `tests/` - unit tests for planning and non-Pro Tools logic.
- `docs/` - research notes, template analysis, and implementation notes.

## Run Tests

```bash
source .venv/bin/activate
pytest
```

The full Pro Tools workflow still needs manual validation on real sessions. Unit tests cover the deterministic planning parts, not every GUI automation edge case.

## Feedback Logs

In the app, click `导出反馈日志` after generating or applying a plan. The exported folder contains app state, logs, classification output, template index, import plan, reviewed plan, and apply result when available.

When opening an issue, please include:

- macOS version
- Pro Tools version
- MixPrep preset mode
- whether media mode was Add or Copy
- exported feedback log folder
- screenshots if the final Pro Tools routing or folder layout is wrong

## Vibe Coding Disclosure

MixPrep was built through iterative vibe coding with AI assistance, real Pro Tools experiments, and a lot of local trial and error. That is part of the point: the project is meant to become a free tool that the audio community can inspect, criticize, repair, and improve.

Help wanted:

- better template-general routing logic
- safer macOS Accessibility automation
- more robust PTSL usage
- better audio classification rules and evaluation data
- packaging, signing, and notarization
- clearer UX for non-technical users
- tests with more real-world Pro Tools templates

## Legal

MixPrep is not affiliated with, endorsed by, or sponsored by Avid. Pro Tools is a trademark of Avid Technology, Inc.

## License

MixPrep is licensed under the GNU Affero General Public License v3.0 or later. See [LICENSE](LICENSE).
