#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP_DIR="$ROOT/build/MixPrep.app"
CONTENTS="$APP_DIR/Contents"
MACOS="$CONTENTS/MacOS"
RESOURCES="$CONTENTS/Resources"
MODULE_CACHE="$ROOT/build/module-cache"
BUNDLE_RUNTIME=0

if [[ "${1:-}" == "--bundle-runtime" ]]; then
  BUNDLE_RUNTIME=1
fi

rm -rf "$APP_DIR"
mkdir -p "$MACOS" "$RESOURCES" "$MODULE_CACHE"
cp "$ROOT/apps/MixPrep/Info.plist" "$CONTENTS/Info.plist"
swift -module-cache-path "$MODULE_CACHE" "$ROOT/scripts/generate_app_icon.swift" "$RESOURCES/AppIcon.icns"

swiftc \
  -parse-as-library \
  -module-cache-path "$MODULE_CACHE" \
  -framework SwiftUI \
  -framework AppKit \
  "$ROOT/apps/MixPrep/MixPrepApp.swift" \
  -o "$MACOS/MixPrep"

chmod +x "$MACOS/MixPrep"

if [[ "$BUNDLE_RUNTIME" == "1" ]]; then
  RUNTIME="$RESOURCES/MixPrepRuntime"
  PYINSTALLER_BUILD="$ROOT/build/pyinstaller-build"
  PYINSTALLER_DIST="$ROOT/build/pyinstaller-dist"
  PYINSTALLER_CACHE="$ROOT/build/pyinstaller-cache"
  PYINSTALLER_SPEC="$ROOT/build/pyinstaller-spec"
  rm -rf "$RUNTIME" "$PYINSTALLER_BUILD" "$PYINSTALLER_DIST" "$PYINSTALLER_CACHE" "$PYINSTALLER_SPEC"
  mkdir -p "$RUNTIME/bin"

  PYINSTALLER_CONFIG_DIR="$PYINSTALLER_CACHE" "$ROOT/.venv/bin/python" -m PyInstaller \
    --noconfirm \
    --clean \
    --onedir \
    --name mixprep-cli \
    --distpath "$PYINSTALLER_DIST" \
    --workpath "$PYINSTALLER_BUILD" \
    --specpath "$PYINSTALLER_SPEC" \
    --paths "$ROOT/src" \
    --paths "$ROOT/src/mixprep/ptsl_gen" \
    --hidden-import PTSL_pb2 \
    --hidden-import PTSL_pb2_grpc \
    --add-data "$ROOT/src/mixprep/audioclass_labels.json:mixprep" \
    "$ROOT/scripts/mixprep_cli_entry.py"

  cp -R "$PYINSTALLER_DIST/mixprep-cli" "$RUNTIME/bin/mixprep-cli.bundle"
  ln -sf "mixprep-cli.bundle/mixprep-cli" "$RUNTIME/bin/mixprep-cli"
  cp -R "$ROOT/presets" "$RUNTIME/presets"
  cp -R "$ROOT/templates" "$RUNTIME/templates"
  mkdir -p "$RUNTIME/scripts"
  cp "$ROOT/scripts/protools_ax_dump.swift" "$RUNTIME/scripts/protools_ax_dump.swift"

  PANNS_CHECKPOINT="${MIXPREP_PANNS_CHECKPOINT:-$HOME/panns_data/Cnn14_mAP=0.431.pth}"
  if [[ ! -f "$PANNS_CHECKPOINT" ]]; then
    echo "Missing PANNs checkpoint for self-contained build: $PANNS_CHECKPOINT" >&2
    echo "Set MIXPREP_PANNS_CHECKPOINT or place Cnn14_mAP=0.431.pth in ~/panns_data." >&2
    exit 1
  fi
  mkdir -p "$RUNTIME/models/panns"
  cp "$PANNS_CHECKPOINT" "$RUNTIME/models/panns/$(basename "$PANNS_CHECKPOINT")"

  PANNS_LABELS="$HOME/panns_data/class_labels_indices.csv"
  if [[ ! -f "$PANNS_LABELS" ]]; then
    echo "Missing PANNs labels CSV for self-contained build: $PANNS_LABELS" >&2
    exit 1
  fi
  mkdir -p "$RUNTIME/panns_data"
  cp "$PANNS_LABELS" "$RUNTIME/panns_data/class_labels_indices.csv"
fi

echo "$APP_DIR"
