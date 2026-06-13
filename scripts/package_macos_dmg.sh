#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${1:-0.1.0-alpha}"
RELEASE_DIR="$ROOT/release"
STAGING="$ROOT/build/dmg-staging"
DMG="$RELEASE_DIR/MixPrep-${VERSION}-macOS-arm64.dmg"

"$ROOT/scripts/build_macos_app.sh" --bundle-runtime

rm -rf "$STAGING"
mkdir -p "$STAGING"
cp -R "$ROOT/build/MixPrep.app" "$STAGING/MixPrep.app"
ln -sf /Applications "$STAGING/Applications"
cat > "$STAGING/README_FIRST.txt" <<'EOF'
MixPrep alpha install notes
===========================

English
-------
1. Drag MixPrep.app into Applications.
2. First launch: Control-click or right-click MixPrep.app, choose Open, then confirm Open in the macOS warning dialog.
3. If macOS still blocks the app, run:

   xattr -dr com.apple.quarantine /Applications/MixPrep.app

Only run that command for a MixPrep copy downloaded from a source you trust, such as the official GitHub Release.

中文
----
1. 把 MixPrep.app 拖到 Applications。
2. 第一次启动时，按住 Control 点按或右键点击 MixPrep.app，选择“打开”，然后在 macOS 弹窗里再次确认“打开”。
3. 如果 macOS 仍然阻止启动，运行：

   xattr -dr com.apple.quarantine /Applications/MixPrep.app

只建议对你信任来源的 MixPrep 使用这条命令，例如官方 GitHub Release 下载的版本。
EOF
mkdir -p "$RELEASE_DIR"
rm -f "$DMG"

hdiutil create \
  -volname "MixPrep ${VERSION}" \
  -srcfolder "$STAGING" \
  -ov \
  -format UDZO \
  "$DMG"

echo "$DMG"
