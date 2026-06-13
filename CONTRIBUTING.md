# Contributing To MixPrep

English | [简体中文](CONTRIBUTING.zh-CN.md)

Thank you for considering helping. MixPrep is an early vibe-coding prototype, so the most useful contributions are practical, specific, and grounded in real Pro Tools behavior.

## Good First Contributions

- report a template or routing case that fails
- improve filename classification rules
- add regression tests for a misclassified stem
- improve app copy for non-technical users
- document Pro Tools permission/setup issues
- reduce flaky macOS Accessibility automation

## Before Opening A Pull Request

```bash
source .venv/bin/activate
pytest
scripts/build_macos_app.sh
```

If your change touches real Pro Tools automation, please also describe the manual test session you used.

## Issue Reports

Please use the app's `导出反馈日志` button and attach the generated folder when possible. If the log contains private project names or paths, redact them before sharing.

Useful details:

- macOS version
- Pro Tools version
- preset mode: pop, classical, atmos, or custom
- whether the source audio was imported with Add or Copy
- what you expected
- what MixPrep did instead

## Code Style

- Keep deterministic planning logic testable without Pro Tools.
- Keep Pro Tools, PTSL, and Accessibility calls behind small adapter functions.
- Prefer conservative behavior over clever destructive automation.
- Add tests for bug fixes whenever the behavior can be reproduced without Pro Tools.

