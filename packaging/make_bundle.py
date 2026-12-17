"""Build an offline release bundle for the lathe PC and Windows desktops.

    python packaging/make_bundle.py                 # Linux + Windows scripts, convlathe wheel
    python packaging/make_bundle.py --windows-qt    # also fetch PyQt5 wheels for Windows (needs network)

Output: dist/convlathe-<version>-bundle.zip containing

    conversational_lathe-<version>-py3-none-any.whl
    linux/install.sh, uninstall.sh, convlathe.desktop.in
    windows/install.ps1, uninstall.ps1, convlathe.bat
    wheels/                     (PyQt5 for Windows, only with --windows-qt)
    INSTALL.md, BUILD.txt

Unzip on the target and run linux/install.sh or windows/install.ps1; both pick
up the wheel next to them. The Linux side needs no network because PyQt5 comes
from apt. Run from the repository root of a clean checkout.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from convlathe import __version__  # noqa: E402
from convlathe.environment import _git_revision  # noqa: E402

FILES = {
    "linux/install.sh": "packaging/linux/install.sh",
    "linux/uninstall.sh": "packaging/linux/uninstall.sh",
    "linux/convlathe.desktop.in": "packaging/linux/convlathe.desktop.in",
    "windows/install.ps1": "packaging/windows/install.ps1",
    "windows/uninstall.ps1": "packaging/windows/uninstall.ps1",
    "windows/convlathe.bat": "packaging/windows/convlathe.bat",
    "INSTALL.md": "docs/install.md",
}
EXEC = {"linux/install.sh", "linux/uninstall.sh"}


def _pip(*args: str) -> None:
    subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check", *args], check=True)


def _add(zf: zipfile.ZipFile, arc: str, path: Path) -> None:
    info = zipfile.ZipInfo(arc, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o755 if arc in EXEC else 0o644) << 16
    zf.writestr(info, path.read_bytes())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--windows-qt", action="store_true", help="include PyQt5 wheels for 64-bit Windows")
    ap.add_argument("--windows-python", default="3.13", help="Python version for the Windows wheels")
    ap.add_argument("-o", "--outdir", default=str(ROOT / "dist"))
    a = ap.parse_args(argv)

    rev = _git_revision(ROOT / "convlathe") or "unknown"
    if rev.endswith("+dirty"):
        print("warning: working tree has uncommitted changes", file=sys.stderr)
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        _pip("wheel", "--no-deps", "-q", "-w", str(tmp / "dist"), str(ROOT))
        wheel = next((tmp / "dist").glob("conversational_lathe-*.whl"))
        extra = []
        if a.windows_qt:
            _pip("download", "-q", "--only-binary=:all:", "--platform", "win_amd64",
                 "--python-version", a.windows_python, "-d", str(tmp / "wheels"), "PyQt5>=5.15")
            extra = sorted((tmp / "wheels").glob("*.whl"))
        zpath = out / f"convlathe-{__version__}-bundle.zip"
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        build = (f"Conversational Lathe {__version__}\nsource revision {rev}\n"
                 f"{wheel.name} sha256 {digest}\nbuilt with Python {sys.version.split()[0]}\n")
        with zipfile.ZipFile(zpath, "w") as zf:
            _add(zf, wheel.name, wheel)
            for arc, rel in FILES.items():
                _add(zf, arc, ROOT / rel)
            for w in extra:
                _add(zf, f"wheels/{w.name}", w)
            info = zipfile.ZipInfo("BUILD.txt", date_time=(2026, 1, 1, 0, 0, 0))
            zf.writestr(info, build)
    print(f"wrote {zpath}\n{build}", end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
