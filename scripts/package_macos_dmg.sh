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
mkdir -p "$RELEASE_DIR"
rm -f "$DMG"

hdiutil create \
  -volname "MixPrep ${VERSION}" \
  -srcfolder "$STAGING" \
  -ov \
  -format UDZO \
  "$DMG"

echo "$DMG"
