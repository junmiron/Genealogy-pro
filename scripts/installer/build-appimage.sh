#!/usr/bin/env bash
# Build the Linux x86_64 AppImage: SPA -> PyInstaller onedir -> AppDir -> appimagetool -> SHA-256.
# Artifacts go to .scratch/tmp/installer/ by default; temp files and caches stay under .scratch/.
# Usage: bash scripts/installer/build-appimage.sh [version] [output-dir]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
VERSION="${1:-}"
OUTPUT_DIR="${2:-}"
SCRATCH="$REPO_ROOT/.scratch"
TMP_DIR="$SCRATCH/tmp"
mkdir -p "$TMP_DIR"
export TMPDIR="$TMP_DIR"
export TMP="$TMP_DIR"
export TEMP="$TMP_DIR"
export npm_config_cache="$SCRATCH/cache/npm"
export PYINSTALLER_CONFIG_DIR="$SCRATCH/cache/pyinstaller"

cd "$REPO_ROOT"

if [ -z "$VERSION" ]; then
  VERSION="$(sed -n 's/^version = "\([^"]*\)".*/\1/p' pyproject.toml | head -n 1)"
fi
if [ -z "$VERSION" ]; then
  echo "Could not read the version from pyproject.toml; pass the version as the first argument." >&2
  exit 1
fi

if [ -z "$OUTPUT_DIR" ]; then
  OUTPUT_DIR="$TMP_DIR/installer"
fi
mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR="$(cd "$OUTPUT_DIR" && pwd)"

(cd "$REPO_ROOT/web" && npm ci && npm run build)
if [ ! -f "$REPO_ROOT/web/dist/index.html" ]; then
  echo "The SPA build is missing at $REPO_ROOT/web/dist" >&2
  exit 1
fi

PY_WORK="$TMP_DIR/pyinstaller-linux/build"
PY_DIST="$TMP_DIR/pyinstaller-linux/dist"
mkdir -p "$PY_WORK" "$PY_DIST"
uv run pyinstaller --noconfirm --clean --workpath "$PY_WORK" --distpath "$PY_DIST" \
  "$SCRIPT_DIR/genealogy-pro-linux.spec"

PAYLOAD="$PY_DIST/GenealogyPro"
for binary in gpro GenealogyPro; do
  if [ ! -f "$PAYLOAD/$binary" ]; then
    echo "PyInstaller payload is missing $binary at $PAYLOAD" >&2
    exit 1
  fi
done

APPDIR="$TMP_DIR/appimage/GenealogyPro.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" \
  "$APPDIR/usr/bin" \
  "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
  "$APPDIR/usr/share/applications"
cp -a "$PAYLOAD" "$APPDIR/usr/lib/genealogy-pro"
cp "$SCRIPT_DIR/genealogy-pro.png" "$APPDIR/genealogy-pro.png"
cp "$SCRIPT_DIR/genealogy-pro.png" "$APPDIR/.DirIcon"
cp "$SCRIPT_DIR/genealogy-pro.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/genealogy-pro.png"
cp "$SCRIPT_DIR/genealogy-pro.desktop" "$APPDIR/genealogy-pro.desktop"
cp "$SCRIPT_DIR/genealogy-pro.desktop" "$APPDIR/usr/share/applications/genealogy-pro.desktop"

cat > "$APPDIR/usr/bin/GenealogyPro" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/../lib/genealogy-pro/GenealogyPro" "$@"
EOF
cat > "$APPDIR/usr/bin/gpro" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/../lib/genealogy-pro/gpro" "$@"
EOF
chmod +x "$APPDIR/usr/bin/GenealogyPro" "$APPDIR/usr/bin/gpro"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PATH="$HERE/usr/bin:$PATH"
if [ "${1:-}" = "gpro" ]; then
  shift
  exec "$HERE/usr/bin/gpro" "$@"
fi
exec "$HERE/usr/bin/GenealogyPro" "$@"
EOF
chmod +x "$APPDIR/AppRun"

APPIMAGETOOL_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
TOOL_DIR="$SCRATCH/cache/appimage"
TOOL="$TOOL_DIR/appimagetool-x86_64.AppImage"
if [ ! -f "$TOOL" ]; then
  mkdir -p "$TOOL_DIR"
  curl -fsSL -o "$TOOL" \
    "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
fi
if command -v sha256sum >/dev/null 2>&1; then
  TOOL_SHA256="$(sha256sum "$TOOL" | awk '{print $1}')"
else
  TOOL_SHA256="$(shasum -a 256 "$TOOL" | awk '{print $1}')"
fi
if [ "$TOOL_SHA256" != "$APPIMAGETOOL_SHA256" ]; then
  echo "appimagetool checksum mismatch: expected $APPIMAGETOOL_SHA256, got $TOOL_SHA256" >&2
  rm -f "$TOOL"
  exit 1
fi
chmod +x "$TOOL"

APPIMAGE="$OUTPUT_DIR/GenealogyPro-$VERSION-x86_64.AppImage"
rm -f "$APPIMAGE"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$APPIMAGE"
if [ ! -f "$APPIMAGE" ]; then
  echo "Expected AppImage was not produced: $APPIMAGE" >&2
  exit 1
fi
chmod +x "$APPIMAGE"

(
  cd "$OUTPUT_DIR"
  NAME="$(basename "$APPIMAGE")"
  if command -v sha256sum >/dev/null 2>&1; then
    HASH="$(sha256sum "$NAME" | awk '{print $1}')"
  else
    HASH="$(shasum -a 256 "$NAME" | awk '{print $1}')"
  fi
  printf '%s  %s\n' "$HASH" "$NAME" > "$NAME.sha256"
)

echo "AppImage: $APPIMAGE"
echo "Checksum: $APPIMAGE.sha256"
