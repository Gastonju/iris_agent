#!/usr/bin/env bash
# Empaquette le build PyInstaller (dist/iris-agent/, voir build_all.sh) en
# paquet .deb installable via dpkg/apt sur Debian/Ubuntu.
#
# Usage : packaging/linux/build_deb.sh
# Prérequis : dist/iris-agent/ déjà construit (pyinstaller packaging/iris_agent.spec).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
APP_NAME="iris-agent"
PYINSTALLER_DIST="$PROJECT_ROOT/dist/$APP_NAME"

if [ ! -d "$PYINSTALLER_DIST" ]; then
    echo "Erreur : $PYINSTALLER_DIST introuvable. Lance d'abord :" >&2
    echo "  pyinstaller packaging/iris_agent.spec --distpath dist --workpath build --noconfirm" >&2
    exit 1
fi

VERSION="$(tr -d '[:space:]' < "$PROJECT_ROOT/VERSION")"
PKG_DIR="$PROJECT_ROOT/build/deb/${APP_NAME}_${VERSION}_amd64"

echo "--- Préparation de l'arborescence Debian ---"
rm -rf "$PKG_DIR"
mkdir -p "$PKG_DIR/DEBIAN"
mkdir -p "$PKG_DIR/opt/$APP_NAME"
mkdir -p "$PKG_DIR/usr/bin"
mkdir -p "$PKG_DIR/usr/share/applications"
mkdir -p "$PKG_DIR/usr/share/pixmaps"

cp -r "$PYINSTALLER_DIST/." "$PKG_DIR/opt/$APP_NAME/"
ln -s "/opt/$APP_NAME/$APP_NAME" "$PKG_DIR/usr/bin/$APP_NAME"
cp "$PROJECT_ROOT/packaging/linux/iris-agent.desktop" "$PKG_DIR/usr/share/applications/iris-agent.desktop"
cp "$PROJECT_ROOT/assets/icon/icon.png" "$PKG_DIR/usr/share/pixmaps/iris-agent.png"

sed "s/__VERSION__/$VERSION/" "$PROJECT_ROOT/packaging/linux/deb/control.template" > "$PKG_DIR/DEBIAN/control"

echo "--- Construction du .deb ---"
mkdir -p "$PROJECT_ROOT/dist"
OUTPUT="$PROJECT_ROOT/dist/${APP_NAME}_${VERSION}_amd64.deb"
rm -f "$OUTPUT"
dpkg-deb --build --root-owner-group "$PKG_DIR" "$OUTPUT"

echo ".deb créé : $OUTPUT"
