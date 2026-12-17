#!/bin/sh
# Build LinuxCNC's standalone rs274 interpreter (src/emc/sai) for native replay.
#
#   tools/native/build_rs274.sh [prefix] [tag]      default: ~/.cache/convlathe/linuxcnc v2.9.10
#
# Then:  export CONVLATHE_RS274=<prefix>/bin/rs274
#        python3 -m convlathe native examples/*.json
#
# Only the rs274 target is built (about 20 s on 4 cores). The SAI printer is
# patched to print "#LINE n" before each motion call (patch_saicanon.py);
# the interpreter itself is untouched. Tested on Ubuntu 24.04 and meant for
# Debian 12/13. Needs sudo for apt unless the packages are already present.
# The result is a simulator: it is never qualification evidence.
set -eu
PREFIX=${1:-$HOME/.cache/convlathe/linuxcnc}
TAG=${2:-v2.9.10}
HERE=$(cd "$(dirname "$0")" && pwd)

if [ "${SKIP_APT:-0}" != 1 ]; then
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
    build-essential autoconf automake libtool pkg-config git \
    libboost-python-dev python3-dev python3-tk libtirpc-dev libudev-dev \
    libreadline-dev libedit-dev tcl8.6-dev tk8.6-dev libxmu-dev libxinerama-dev \
    libglu1-mesa-dev libgl1-mesa-dev libxaw7-dev libncurses-dev libgpiod-dev \
    yapps2 python3-yapps intltool gettext psmisc >/dev/null
fi

if [ ! -d "$PREFIX/src" ]; then
  mkdir -p "$(dirname "$PREFIX")"
  git clone -q --depth 1 --branch "$TAG" https://github.com/LinuxCNC/linuxcnc "$PREFIX"
fi
python3 "$HERE/patch_saicanon.py" "$PREFIX/src/emc/sai/saicanon.cc"

# configure must find the distribution Python that boost-python and tkinter
# were built for, not a newer /usr/local one
SYSPY=$(ls /usr/bin/python3.[0-9]* 2>/dev/null | grep -E 'python3\.[0-9]+$' | while read p; do
  v=$(basename "$p" | sed 's/python//; s/\.//'); [ -e "/usr/lib/x86_64-linux-gnu/libboost_python$v.so" ] && echo "$p"; done | tail -1)
SYSPY=${SYSPY:-/usr/bin/python3}
SHIM=$(mktemp -d)
ln -s "$SYSPY" "$SHIM/python3"; ln -s "$SYSPY" "$SHIM/python"
export PATH="$SHIM:/usr/sbin:/usr/bin:/sbin:/bin"

cd "$PREFIX/src"
[ -x configure ] || ./autogen.sh >/dev/null
PYTHON_BIN=$(basename "$SYSPY") ./configure --with-realtime=uspace --disable-gtk --disable-gtk2 \
  --disable-check-runtime-deps --disable-userspace-pci --without-libmodbus --without-libusb-1.0 >/dev/null
make -j"$(nproc)" ../bin/rs274 >/dev/null
echo "LinuxCNC ${TAG#v} (source build, rs274 + #LINE patch)" > "$PREFIX/bin/rs274.version"
rm -rf "$SHIM"
echo "built $PREFIX/bin/rs274"
echo "export CONVLATHE_RS274=$PREFIX/bin/rs274"
