# 参与贡献 MixPrep

[English](CONTRIBUTING.md) | 简体中文

感谢你愿意帮助这个项目。MixPrep 目前是早期 vibe coding 原型，所以最有价值的贡献是具体、可复现、来自真实 Pro Tools 工作流的问题和修复。

## 适合开始的贡献

- 报告某个模板或路由场景失败
- 改进文件名分类规则
- 为一次误识别添加回归测试
- 改进 app 文案，让非技术用户更容易理解
- 记录 Pro Tools 权限和安装问题
- 降低 macOS Accessibility 自动化的不稳定性

## 提交 PR 前

```bash
source .venv/bin/activate
pytest
scripts/build_macos_app.sh
```

如果你的修改涉及真实 Pro Tools 自动化，请说明你使用的手动测试工程。

## Issue 反馈

请尽量使用 app 里的 `导出反馈日志`，并附上生成的文件夹。如果日志里包含私人项目名或路径，请先打码。

有用的信息：

- macOS 版本
- Pro Tools 版本
- preset 模式：pop、classical、atmos 或 custom
- 音频导入方式是 Add 还是 Copy
- 你期望发生什么
- MixPrep 实际做了什么

## 代码风格

- 确定性的规划逻辑应该能在不打开 Pro Tools 的情况下测试。
- Pro Tools、PTSL 和 Accessibility 调用尽量放在小的适配函数后面。
- 优先保守可靠，不要做聪明但有破坏风险的自动化。
- 如果 bug 可以在不依赖 Pro Tools 的情况下复现，请尽量加测试。

