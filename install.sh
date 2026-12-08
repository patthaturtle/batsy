#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/64x64/apps"

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"

ln -sf "$PROJECT_ROOT/bin/batsy" "$BIN_DIR/batsy"
chmod +x "$PROJECT_ROOT/bin/batsy"

install -m 644 "$PROJECT_ROOT/batsy.desktop" "$APP_DIR/batsy.desktop"
if [[ -f "$PROJECT_ROOT/assets/sprites/perch_idle.png" ]]; then
    install -m 644 "$PROJECT_ROOT/assets/sprites/perch_idle.png" "$ICON_DIR/batsy.png"
fi

echo "Installed Batsy:"
echo "  Binary:  $BIN_DIR/batsy -> $PROJECT_ROOT/bin/batsy"
echo "  Desktop: $APP_DIR/batsy.desktop"
echo ""
echo "Make sure ~/.local/bin is in your PATH, then run: batsy"
