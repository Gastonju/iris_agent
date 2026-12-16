#!/usr/bin/env bash
# Gèle Iris avec PyInstaller puis construit l'AppImage ET le .deb à partir du
# même build (jamais deux gels PyInstaller séparés — plus lent, et source
# possible de divergence entre les deux paquets).
#
# Usage : packaging/linux/build_all.sh
# Doit tourner sur un vrai Linux (PyInstaller ne fait pas de cross-compilation
# depuis Windows/macOS) avec pyinstaller/pillow installés (requirements-dev.txt).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== 1/3 : gel PyInstaller (dist/iris-agent/) ==="
cd "$PROJECT_ROOT"
pyinstaller packaging/iris_agent.spec --distpath dist --workpath build --noconfirm

echo "=== 2/3 : AppImage ==="
"$SCRIPT_DIR/build_appimage.sh"

echo "=== 3/3 : .deb ==="
"$SCRIPT_DIR/build_deb.sh"

echo "=== Terminé : voir dist/ ==="
ls -la "$PROJECT_ROOT/dist/"*.AppImage "$PROJECT_ROOT/dist/"*.deb 2>/dev/null || true
