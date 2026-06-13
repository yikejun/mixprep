# MixPrep

[English](README.md) | 简体中文

MixPrep 是一个实验性的 macOS app 和 Python 工具包，用来把原始分轨整理并导入到 Pro Tools 混音工程中。它会读取 Pro Tools 模板、识别音频文件、生成可人工确认的导入 Plan，然后执行新建轨道、路由、命名、颜色、声像、音频导入和去除无声片段等步骤。

> 重要说明：这个项目是 vibe coding 原型。它目前能在作者本地 Pro Tools 环境中工作，但仍然很年轻，也有很多不够工程化、不够稳定的地方。非常需要音频工程师、混音师、后期从业者、Swift/macOS 开发者、Python 开发者和 Pro Tools 高手一起帮助优化。

## 平台支持

MixPrep 目前 **只支持 macOS**。暂不支持 Windows。

## 模板免责声明

包内现有三个模板 `pop`、`classical`、`atmos` 是作者自用模板，只代表作者个人的路由习惯、命名习惯和混音工作流偏好。

由于目前测试模板和测试素材都有限，MixPrep 不能保证对所有人的模板、所有录音棚的路由逻辑都具备极致的通用性和正确性。导入前一定要检查生成的 Plan，并且建议永远在 Pro Tools 工程副本上测试。

使用自定义模板时，请避免空的普通文件夹或空的 Routing Folder。每个普通文件夹 / Routing Folder 里面最好至少保留一条音频轨，这样 MixPrep 才能更可靠地读取文件夹结构和路由意图。

## 当前状态

- 内置模板模式：`pop`、`classical`、`atmos`。
- 自定义模板模式可以读取当前已打开的 Pro Tools 工程。
- Plan 确认界面可以在导入前手动调整目标轨、文件夹和路由。
- 导入流程支持 Add/Copy、轨道颜色、声像和 clip 级别去除无声片段。
- PTSL 暴露能力不足的地方会使用 macOS Accessibility 自动化。
- app 内可以导出反馈日志，方便提交 issue。

这个项目还不是生产级稳定软件。请务必在工程副本上测试。

版本记录见 [CHANGELOG.md](CHANGELOG.md)。

## 使用要求

- macOS
- 支持 PTSL / Scripting SDK 的 Pro Tools
- MixPrep 需要以下 macOS 权限：
  - 辅助功能
  - 自动化控制 System Events
  - 自动化控制 Pro Tools

Release DMG 目标是完全自包含，会带上 MixPrep 需要的 Python runtime。开发者仍然可以从源码使用本地虚拟环境。

## 从 DMG 安装

1. 从 GitHub Releases 下载 `MixPrep-*-macOS-arm64.dmg`。
2. 打开 DMG。
3. 把 `MixPrep.app` 拖到 `Applications`。
4. 第一次启动时，按住 Control 点按或右键点击 `MixPrep.app`，选择 `打开`，然后在 macOS 弹窗里再次确认 `打开`。
5. 打开 MixPrep 后，按授权向导完成权限设置。

当前 release 包是未签名 alpha 版本。macOS 可能会显示安全提示。代码签名和公证是后续计划。

如果右键 `打开` 后 macOS 仍然阻止启动，可以移除下载隔离标记：

```bash
xattr -dr com.apple.quarantine /Applications/MixPrep.app
```

只建议对你信任来源的 MixPrep 使用这条命令，例如官方 GitHub Release 下载的版本。

## 开发环境

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## 构建 app

开发构建：

```bash
scripts/build_macos_app.sh
open build/MixPrep.app
```

自包含 app 构建：

```bash
scripts/build_macos_app.sh --bundle-runtime
```

生成 DMG：

```bash
scripts/package_macos_dmg.sh 0.1.0-alpha
```

生成的 app 和 release 产物不会提交到 Git。

## CLI 示例

```bash
mixprep session status
mixprep preset prepare-import --help
mixprep preset apply-import-plan --help
```

真实工作流建议优先使用 app，因为 app 提供了写入 Pro Tools 前的 Plan 确认界面。

## 仓库结构

- `apps/MixPrep/` - SwiftUI macOS app。
- `src/mixprep/` - Python 规划、识别、PTSL 和 Pro Tools 自动化逻辑。
- `presets/` - 规则和模板配置。
- `templates/` - 内置 Pro Tools 模板工程。
- `tests/` - 不依赖 Pro Tools 的单元测试。
- `docs/` - 研究记录、模板分析和实现说明。

## 运行测试

```bash
source .venv/bin/activate
pytest
```

完整 Pro Tools 流程仍需要在真实工程中手动验证。单元测试主要覆盖确定性的规划逻辑，不覆盖所有 GUI 自动化边界情况。

## 反馈日志

在 app 里生成或执行 Plan 后，点击 `导出反馈日志`。导出的文件夹会包含 app 状态、日志、分类结果、模板索引、导入 Plan、人工确认后的 Plan 和执行结果。

提交 issue 时请尽量提供：

- macOS 版本
- Pro Tools 版本
- MixPrep 模板模式
- Add 还是 Copy
- 导出的反馈日志文件夹
- 如果 Pro Tools 最终路由或文件夹结构错误，请附截图

## Vibe Coding 说明

MixPrep 是通过 AI 辅助、真实 Pro Tools 测试和大量本地试错逐步 vibe coding 出来的。这也是项目公开的原因之一：希望它成为一个免费的、可以被音频社区检查、批评、修复和改进的工具。

目前尤其需要帮助：

- 更通用的模板路由理解逻辑
- 更稳定的 macOS Accessibility 自动化
- 更可靠的 PTSL 使用方式
- 更好的音频识别规则和评估素材
- 打包、签名、公证
- 更适合非技术用户的 UX
- 更多真实 Pro Tools 模板和工程测试

## 法律说明

MixPrep 与 Avid 没有关联，也未获得 Avid 背书或赞助。Pro Tools 是 Avid Technology, Inc. 的商标。

## 许可证

MixPrep 使用 GNU Affero General Public License v3.0 or later。详见 [LICENSE](LICENSE)。
