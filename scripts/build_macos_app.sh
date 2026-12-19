#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ "${1:-}" != "--dev" ]; then
  exec "$ROOT_DIR/scripts/build_dmg_installer.sh"
fi

DIST_DIR="$ROOT_DIR/dist"
APP_BUNDLE="$DIST_DIR/FloeScholar.app"
LEGACY_BUNDLE="$DIST_DIR/PaperList.app"
CONTENTS="$APP_BUNDLE/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"
APP_RES_BUNDLE="$RES_DIR/app_bundle"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3)}"
ICON_VARIANT="${ICON_VARIANT:-v1_floe_book}"

echo "=== 1. 构建前端静态资源 ==="
cd "$ROOT_DIR/frontend"
npm run build

echo "=== 2. 初始化打包目录并生成 FloeScholar.icns（样式：${ICON_VARIANT}） ==="
rm -rf "$APP_BUNDLE" "$LEGACY_BUNDLE"
mkdir -p "$MACOS_DIR" "$APP_RES_BUNDLE/backend" "$APP_RES_BUNDLE/scripts"

"$PYTHON_BIN" "$ROOT_DIR/scripts/generate_icon.py" "$RES_DIR/FloeScholar.icns" --variant "$ICON_VARIANT"

echo "=== 3. 复制后端源码、前端构建产物与初始化脚本 ==="
rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT_DIR/backend/" "$APP_RES_BUNDLE/backend/"
cp "$ROOT_DIR/scripts/seed_demo_paper.py" "$APP_RES_BUNDLE/scripts/"

echo "=== 4. 编译 Swift 6 原生 macOS 主程序 ==="
swiftc -O \
  -target arm64-apple-macosx14.0 \
  -framework AppKit \
  -framework WebKit \
  -framework UniformTypeIdentifiers \
  "$ROOT_DIR/macos-app/Sources/PaperListApp/main.swift" \
  -o "$MACOS_DIR/FloeScholar"

cp "$ROOT_DIR/macos-app/Info.plist" "$CONTENTS/Info.plist"
chmod +x "$MACOS_DIR/FloeScholar"

echo "=== 5. 本地 Ad-hoc 代码签名与校验 ==="
codesign --force --deep --sign - "$APP_BUNDLE"
codesign --verify --deep --strict "$APP_BUNDLE"

echo "=== 6. 同步安装至 ~/Applications/FloeScholar.app ==="
mkdir -p "$HOME/Applications"
rm -rf "$HOME/Applications/FloeScholar.app" "$HOME/Applications/PaperList.app"
ditto "$APP_BUNDLE" "$HOME/Applications/FloeScholar.app"

echo "=== 构建完成 ==="
echo "工作区产物: $APP_BUNDLE"
echo "用户应用目录: $HOME/Applications/FloeScholar.app"
