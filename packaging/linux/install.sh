#!/bin/sh
# Install Conversational Lathe for the current user on Debian (lathe PC or desktop).
#
#   packaging/linux/install.sh                 # from a source checkout
#   packaging/linux/install.sh --from FILE.whl # from a built wheel
#   packaging/linux/install.sh --editable      # development: track the checkout
#
# Layout (nothing outside $HOME, no sudo):
#   ~/.local/share/convlathe/venv    venv built on the SYSTEM python3 with
#                                    --system-site-packages, so Debian's PyQt5 and
#                                    LinuxCNC's python bindings are used as-is
#   ~/.local/bin/convlathe[-gui]     launchers
#   ~/.local/share/applications/convlathe.desktop
#
# Works offline: PyQt5 comes from apt and the core has no dependencies, so pip
# never touches the network (--no-deps --no-index --no-build-isolation).
set -eu

PREFIX="${CONVLATHE_PREFIX:-$HOME/.local}"
APPDIR="$PREFIX/share/convlathe"
VENV="$APPDIR/venv"
BINDIR="$PREFIX/bin"
DESKTOPDIR="$PREFIX/share/applications"
PY="${PYTHON:-/usr/bin/python3}"
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(cd "$HERE/../.." && pwd)"
FROM=""
EDITABLE=0
HEADLESS=0
DESKTOP=1

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; echo "Options: --from PATH --editable --headless --no-desktop --python PY"; }

while [ $# -gt 0 ]; do
    case "$1" in
        --from) FROM="$2"; shift 2 ;;
        --editable) EDITABLE=1; shift ;;
        --headless) HEADLESS=1; shift ;;
        --no-desktop) DESKTOP=0; shift ;;
        --python) PY="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

say() { printf '%s\n' "$*"; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }

# 1. Interpreter: the system python3 (3.13 on Debian 13, 3.11 on Debian 12).
command -v "$PY" >/dev/null 2>&1 || die "$PY not found (apt install python3)"
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
    || die "$("$PY" -V 2>&1) is too old; Conversational Lathe needs Python 3.11 or newer"
say "python: $("$PY" -V 2>&1) at $PY"

# 2. Source to install.
if [ -n "$FROM" ]; then
    [ -e "$FROM" ] || die "$FROM does not exist"
    TARGET="$(cd "$(dirname "$FROM")" && pwd)/$(basename "$FROM")"
    [ "$EDITABLE" -eq 1 ] && die "--editable needs a source checkout, not --from"
elif [ -f "$SRC/pyproject.toml" ] && [ -d "$SRC/convlathe" ]; then
    TARGET="$SRC"
else
    # Release bundle layout: <bundle>/linux/install.sh next to <bundle>/*.whl
    TARGET="$(ls "$HERE"/../conversational_lathe-*.whl 2>/dev/null | tail -n 1 || true)"
    [ -n "$TARGET" ] || die "run from a source checkout or a release bundle, or pass --from FILE.whl"
    [ "$EDITABLE" -eq 1 ] && die "--editable needs a source checkout"
    FROM="$TARGET"
fi

# 3. Debian packages. Report all missing ones at once rather than installing them.
missing=""
"$PY" -c 'import ensurepip, venv' 2>/dev/null || missing="$missing python3-venv"
# setuptools is only needed to build from a checkout; a wheel installs without it.
if [ -z "$FROM" ]; then
    "$PY" -c 'import setuptools' 2>/dev/null || missing="$missing python3-setuptools"
fi
if [ "$HEADLESS" -eq 0 ]; then
    "$PY" -c 'import PyQt5.QtWidgets' 2>/dev/null || missing="$missing python3-pyqt5"
fi
if [ -n "$missing" ]; then
    die "missing Debian packages:$missing
  sudo apt install$missing
(or rerun with --headless to skip the desktop workspace)"
fi

# 4. Fresh venv on the system interpreter. Rebuilt each time so an interpreter
#    upgrade (e.g. Debian 12 -> 13) never leaves a stale venv behind.
mkdir -p "$APPDIR" "$BINDIR"
rm -rf "$VENV"
"$PY" -m venv --system-site-packages "$VENV"
PIP="$VENV/bin/python -m pip --disable-pip-version-check --no-input"
if [ "$EDITABLE" -eq 1 ]; then
    $PIP install --no-deps --no-index --no-build-isolation -e "$TARGET"
else
    $PIP install --no-deps --no-index --no-build-isolation "$TARGET"
fi

# 5. Launchers. Plain wrappers (not symlinks) so PATH order cannot pick up a
#    different interpreter.
for name in convlathe convlathe-gui; do
    cat > "$BINDIR/$name" <<WRAP
#!/bin/sh
exec "$VENV/bin/$name" "\$@"
WRAP
    chmod 755 "$BINDIR/$name"
done

if [ "$DESKTOP" -eq 1 ] && [ "$HEADLESS" -eq 0 ]; then
    mkdir -p "$DESKTOPDIR"
    sed "s|@BINDIR@|$BINDIR|g" "$HERE/convlathe.desktop.in" > "$DESKTOPDIR/convlathe.desktop"
    chmod 644 "$DESKTOPDIR/convlathe.desktop"
    # UX22: the app's own icon (the window sets desktop file name "convlathe")
    ICONDIR="$PREFIX/share/icons/hicolor/256x256/apps"
    ICON_SRC="$("$VENV/bin/python" -c 'import convlathe.gui, pathlib; print(pathlib.Path(convlathe.gui.__file__).parent / "resources" / "convlathe.png")' 2>/dev/null || true)"
    if [ -n "$ICON_SRC" ] && [ -f "$ICON_SRC" ]; then
        mkdir -p "$ICONDIR"
        cp "$ICON_SRC" "$ICONDIR/convlathe.png"
        command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q "$PREFIX/share/icons/hicolor" 2>/dev/null || true
    fi
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DESKTOPDIR" 2>/dev/null || true
fi

# 6. Record what was installed and check it.
"$VENV/bin/convlathe" doctor --json $( [ "$HEADLESS" -eq 1 ] && echo --headless ) > "$APPDIR/install-record.json" || true
say ""
if [ "$HEADLESS" -eq 1 ]; then
    "$VENV/bin/convlathe" doctor --headless
else
    "$VENV/bin/convlathe" doctor
fi
say ""
say "installed: $BINDIR/convlathe, $BINDIR/convlathe-gui"
say "record:    $APPDIR/install-record.json"
case ":$PATH:" in *":$BINDIR:"*) ;; *) say "note: $BINDIR is not on PATH; log out and back in, or add it to ~/.profile" ;; esac
