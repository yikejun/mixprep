# Changelog

All notable changes to MixPrep will be documented in this file.

## [0.1.0-alpha] - 2026-06-13

### English

Initial alpha release.

- Added the MixPrep macOS app shell.
- Added a self-contained DMG packaging workflow for Apple Silicon macOS.
- Bundled the CLI runtime, presets, and three personal Pro Tools template sessions.
- Added workflow support for template selection, audio analysis, import planning, user confirmation, Pro Tools import execution, pan/routing planning, silence stripping, and log/report export.
- Added macOS Accessibility automation support for Pro Tools UI operations where the official SDK is not enough.
- Added AGPL-3.0-or-later licensing and open-source contribution documents.

Known limits:

- macOS only.
- Unsigned and not notarized yet, so Gatekeeper may show a security warning. Users should launch with right-click `Open`, or remove the quarantine flag if macOS still blocks the app.
- The bundled Pop, Classical, and Atmos templates are the author's personal templates and do not guarantee perfect generality.
- This is a vibe-coded alpha prototype and still needs community review, testing, and optimization.

### 中文

第一个 alpha 版本。

- 增加 MixPrep macOS 客户端外壳。
- 增加 Apple Silicon macOS 的自包含 DMG 打包流程。
- 内置 CLI 运行时、预设和三个作者自用 Pro Tools 模板工程。
- 增加模板选择、音频分析、导入计划、用户确认、Pro Tools 导入执行、声像/路由规划、去除无声片段、日志/报告导出等流程。
- 增加 macOS 辅助功能自动化，用于官方 SDK 暂时覆盖不到的 Pro Tools UI 操作。
- 增加 AGPL-3.0-or-later 授权和开源协作文档。

已知限制：

- 目前仅支持 macOS。
- 当前安装包尚未签名和公证，macOS 可能会弹出安全提示。用户需要通过右键 `打开` 启动；如果仍被阻止，可以移除下载隔离标记。
- 内置的 Pop、Classical、Atmos 模板是作者个人自用模板，不保证极致通用性。
- 这是 vibe coding 产物的 alpha 原型，仍需要社区一起测试、审查和优化。
