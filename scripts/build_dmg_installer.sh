#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
BUILD_DIR="$ROOT_DIR/build/dmg_build"
PYI_DIST="$BUILD_DIR/pyinstaller_dist"
PYI_WORK="$BUILD_DIR/pyinstaller_work"
DMG_STAGE="$BUILD_DIR/dmg_stage"

APP_NAME="FloeScholar"
APP_VERSION="1.0.0"
APP_BUNDLE="$DIST_DIR/${APP_NAME}.app"
DMG_NAME="${APP_NAME}-${APP_VERSION}-macOS-arm64.dmg"
DMG_PATH="$DIST_DIR/${DMG_NAME}"

CONTENTS="$APP_BUNDLE/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"
RUNTIME_DIR="$RES_DIR/backend_runtime"

PYTHON_BIN="${PYTHON_BIN:-$(command -v python3)}"
ICON_VARIANT="${ICON_VARIANT:-v1_floe_book}"

echo "=== 1. 构建前端静态资源 ==="
cd "$ROOT_DIR/frontend"
npm run build

echo "=== 2. 使用 PyInstaller 冻结独立后端运行时（arm64） ==="
rm -rf "$BUILD_DIR"
mkdir -p "$PYI_DIST" "$PYI_WORK" "$DMG_STAGE" "$DIST_DIR"

"$PYTHON_BIN" -m PyInstaller \
  --noconfirm \
  --clean \
  --onedir \
  --name floescholar-backend \
  --distpath "$PYI_DIST" \
  --workpath "$PYI_WORK" \
  --specpath "$BUILD_DIR" \
  --paths "$ROOT_DIR" \
  --add-data "$ROOT_DIR/backend/static:backend/static" \
  --add-data "$ROOT_DIR/backend/data:backend/data" \
  --collect-data certifi \
  --hidden-import backend.main \
  --hidden-import backend.routers.library \
  --hidden-import backend.routers.reader \
  --hidden-import backend.routers.translation \
  --hidden-import backend.routers.chat \
  --hidden-import backend.routers.notes \
  --hidden-import backend.routers.discover \
  --hidden-import backend.routers.dictionary \
  --hidden-import backend.routers.settings \
  --hidden-import backend.routers.stats \
  --hidden-import uvicorn.logging \
  --hidden-import uvicorn.loops.auto \
  --hidden-import uvicorn.protocols.http.auto \
  --hidden-import uvicorn.protocols.websockets.auto \
  --hidden-import uvicorn.lifespan.on \
  --hidden-import anyio._backends._asyncio \
  --hidden-import h11 \
  --hidden-import multipart \
  --hidden-import python_multipart \
  --hidden-import fitz \
  --hidden-import pymupdf \
  --hidden-import fontTools.ttLib \
  --hidden-import bs4 \
  --hidden-import lxml \
  --hidden-import lxml.etree \
  --hidden-import lxml._elementpath \
  --exclude-module torch \
  --exclude-module torchvision \
  --exclude-module torchaudio \
  --exclude-module numpy \
  --exclude-module scipy \
  --exclude-module pandas \
  --exclude-module matplotlib \
  --exclude-module sklearn \
  --exclude-module seaborn \
  --exclude-module statsmodels \
  --exclude-module PIL \
  --exclude-module openpyxl \
  --exclude-module docx \
  --exclude-module pptx \
  --exclude-module tqdm \
  --exclude-module sympy \
  --exclude-module IPython \
  --exclude-module jupyter \
  --exclude-module notebook \
  --exclude-module pytest \
  --exclude-module tkinter \
  --exclude-module _tkinter \
  --exclude-module setuptools \
  --exclude-module pip \
  --exclude-module PyInstaller \
  --exclude-module numba \
  --exclude-module llvmlite \
  --exclude-module cv2 \
  "$ROOT_DIR/backend/standalone_server.py"

echo "=== 3. 组装独立版 FloeScholar.app ==="
rm -rf "$APP_BUNDLE" "$DIST_DIR/PaperList.app"
mkdir -p "$MACOS_DIR" "$RES_DIR"

"$PYTHON_BIN" "$ROOT_DIR/scripts/generate_icon.py" "$RES_DIR/FloeScholar.icns" --variant "$ICON_VARIANT"

# 使用 ditto 保持符号链接与文件权限，严禁使用 cp -r
ditto "$PYI_DIST/floescholar-backend" "$RUNTIME_DIR"

echo "=== 4. 编译 Swift 原生 macOS 宿主程序 ==="
swiftc -O \
  -target arm64-apple-macosx13.0 \
  -framework AppKit \
  -framework WebKit \
  -framework UniformTypeIdentifiers \
  "$ROOT_DIR/macos-app/Sources/PaperListApp/main.swift" \
  -o "$MACOS_DIR/FloeScholar"

cp "$ROOT_DIR/macos-app/Info.plist" "$CONTENTS/Info.plist"
chmod +x "$MACOS_DIR/FloeScholar" "$RUNTIME_DIR/floescholar-backend"

echo "=== 5. 自底向上 Ad-hoc 代码签名与严格校验 ==="
xattr -cr "$APP_BUNDLE"

# 先签名所有内层 Mach-O 二进制（.dylib / .so / 可执行文件），最后签名主程序与 .app 包
while IFS= read -r -d '' candidate; do
  if [ "$candidate" = "$RUNTIME_DIR/floescholar-backend" ]; then
    continue
  fi
  if file -b "$candidate" | grep -q "Mach-O"; then
    codesign --force --sign - --timestamp=none "$candidate"
  fi
done < <(find "$RUNTIME_DIR" -type f -print0)

codesign --force --sign - --timestamp=none "$RUNTIME_DIR/floescholar-backend"
codesign --force --sign - --timestamp=none "$MACOS_DIR/FloeScholar"
codesign --force --sign - --timestamp=none "$APP_BUNDLE"
codesign --verify --deep --strict "$APP_BUNDLE"

echo "=== 6. 制作拖拽式 DMG 安装镜像 ==="
rm -f "$DMG_PATH"
ditto "$APP_BUNDLE" "$DMG_STAGE/${APP_NAME}.app"
ln -s /Applications "$DMG_STAGE/Applications"

hdiutil create \
  -volname "$APP_NAME" \
  -srcfolder "$DMG_STAGE" \
  -ov \
  -format UDZO \
  "$DMG_PATH"

echo "=== 7. 同步安装独立版至 ~/Applications/FloeScholar.app ==="
mkdir -p "$HOME/Applications"
rm -rf "$HOME/Applications/FloeScholar.app" "$HOME/Applications/PaperList.app"
ditto "$APP_BUNDLE" "$HOME/Applications/FloeScholar.app"

echo "=== 构建完成 ==="
echo "独立 App 包 : $APP_BUNDLE ($(du -sh "$APP_BUNDLE" | awk '{print $1}'))"
echo "DMG 安装包  : $DMG_PATH ($(du -sh "$DMG_PATH" | awk '{print $1}'))"
echo "本机安装目录: $HOME/Applications/FloeScholar.app"
