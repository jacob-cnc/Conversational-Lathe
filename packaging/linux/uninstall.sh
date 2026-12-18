#!/bin/sh
# Remove a per-user install made by install.sh. Jobs, NGC files and the
# recovery folder (~/.convlathe) are left alone.
set -eu
PREFIX="${CONVLATHE_PREFIX:-$HOME/.local}"
rm -rf "$PREFIX/share/convlathe"
rm -f "$PREFIX/bin/convlathe" "$PREFIX/bin/convlathe-gui" "$PREFIX/share/applications/convlathe.desktop" \
      "$PREFIX/share/icons/hicolor/256x256/apps/convlathe.png"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$PREFIX/share/applications" 2>/dev/null || true
echo "removed Conversational Lathe from $PREFIX (user data in ~/.convlathe kept)"
