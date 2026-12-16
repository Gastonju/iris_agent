#!/usr/bin/env bash
# Empaquette le build PyInstaller (dist/iris-agent/, voir build_all.sh) en
# AppImage portable (aucune installation requise côté utilisateur).
#
# Usage : packaging/linux/build_appimage.sh
# Prérequis : dist/iris-agent/ déjà construit (pyinstaller packaging/iris_agent.spec).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
APP_NAME="iris-agent"
PYINSTALLER_DIST="$PROJECT_ROOT/dist/$APP_NAME"
BUILD_DIR="$PROJECT_ROOT/build/appimage"
APPDIR="$BUILD_DIR/AppDir"
CACHE_DIR="$PROJECT_ROOT/packaging/linux/.cache"
APPIMAGETOOL="$CACHE_DIR/appimagetool-x86_64.AppImage"
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"

if [ ! -d "$PYINSTALLER_DIST" ]; then
    echo "Erreur : $PYINSTALLER_DIST introuvable. Lance d'abord :" >&2
    echo "  pyinstaller packaging/iris_agent.spec --distpath dist --workpath build --noconfirm" >&2
    exit 1
fi

VERSION="$(tr -d '[:space:]' < "$PROJECT_ROOT/VERSION")"

echo "--- Préparation de l'AppDir ---"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin"
cp -r "$PYINSTALLER_DIST/." "$APPDIR/usr/bin/"
cp "$PROJECT_ROOT/packaging/linux/iris-agent.desktop" "$APPDIR/iris-agent.desktop"
cp "$PROJECT_ROOT/assets/icon/icon.png" "$APPDIR/iris-agent.png"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "${0}")")"
exec "$HERE/usr/bin/iris-agent" "$@"
EOF
chmod +x "$APPDIR/AppRun"

if [ ! -x "$APPIMAGETOOL" ]; then
    echo "--- Téléchargement d'appimagetool (mis en cache dans $CACHE_DIR) ---"
    mkdir -p "$CACHE_DIR"
    curl -L --fail -o "$APPIMAGETOOL" "$APPIMAGETOOL_URL"
    chmod +x "$APPIMAGETOOL"
fi

echo "--- Construction de l'AppImage ---"
mkdir -p "$PROJECT_ROOT/dist"
OUTPUT="$PROJECT_ROOT/dist/Iris-Agent-${VERSION}-x86_64.AppImage"
rm -f "$OUTPUT"
# --appimage-extract-and-run : évite de dépendre de FUSE (souvent absent en conteneur).
ARCH=x86_64 "$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUTPUT"

echo "AppImage créée : $OUTPUT"
