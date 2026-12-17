"""Runtime inventory for install checks and qualification evidence.

``convlathe doctor`` prints this. The qualification policy asks that the
interpreter, PyQt5 and package revisions be recorded with any evidence
(architecture A2 runtime baseline); ``inventory()`` gathers them in one place.
Standard library only. Optional pieces (PyQt5, the LinuxCNC Python bindings)
are probed, never required.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import SCHEMA_VERSION, __version__

#: Supported interpreters (docs/install.md). 3.13 is the Debian 13 / Windows
#: target, 3.11 the Debian 12 fallback. Others may work but are unqualified.
TARGET_PYTHONS = ((3, 13), (3, 11))
MIN_PYTHON = (3, 11)


def _git_revision(pkg_dir: Path) -> Optional[str]:
    root = pkg_dir.parent
    if not (root / ".git").exists():
        return None
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--short=12", "HEAD"],
                             capture_output=True, text=True, timeout=5)
        dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() + ("+dirty" if dirty.stdout.strip() else "")


def _pyqt() -> Dict[str, Optional[str]]:
    try:
        from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    except Exception as exc:  # ImportError, or a broken binary wheel
        return {"pyqt5": None, "qt": None, "pyqt5_error": f"{type(exc).__name__}: {exc}"}
    return {"pyqt5": PYQT_VERSION_STR, "qt": QT_VERSION_STR}


def _linuxcnc() -> Dict[str, Optional[str]]:
    try:
        import linuxcnc  # type: ignore[import-not-found]
    except Exception:
        return {"linuxcnc": None}
    ver = getattr(linuxcnc, "version", None)
    return {"linuxcnc": str(ver) if ver else "importable (version unknown)",
            "linuxcnc_module": getattr(linuxcnc, "__file__", None)}


def _os_release() -> Optional[str]:
    try:
        info = platform.freedesktop_os_release()
    except (OSError, AttributeError):
        return None
    return info.get("PRETTY_NAME")


def inventory() -> Dict[str, object]:
    pkg_dir = Path(__file__).resolve().parent
    inv: Dict[str, object] = {
        "convlathe": __version__,
        "schema": SCHEMA_VERSION,
        "source_revision": _git_revision(pkg_dir),
        "package_dir": str(pkg_dir),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "virtualenv": sys.prefix != getattr(sys, "base_prefix", sys.prefix),
        "platform": platform.platform(),
        "os_release": _os_release() if sys.platform.startswith("linux") else None,
        "data_dir": os.environ.get("CONVLATHE_HOME") or str(Path.home() / ".convlathe"),
    }
    inv.update(_pyqt())
    inv.update(_linuxcnc())
    return inv


# PK2: what goes into shared evidence. Paths, usernames and host details stay
# out; only versions that describe the runtime are kept.
_SHAREABLE = ("convlathe", "schema", "source_revision", "python", "virtualenv", "os_release",
              "pyqt5", "qt", "linuxcnc")


def sanitized_inventory(inv: Optional[Dict[str, object]] = None) -> Dict[str, object]:
    """Doctor inventory for evidence records: no personal paths, usernames or
    host names. Diagnostic only; invalidation keys are the profile and code
    digests (qualification.py), not this block."""
    inv = inventory() if inv is None else inv
    out: Dict[str, object] = {}
    for k in _SHAREABLE:
        if k in inv:
            v = inv[k]
            out[k] = v if not isinstance(v, str) or ("/" not in v and "\\" not in v) else "<path omitted>"
    plat = str(inv.get("platform") or "")
    out["platform"] = plat.split("-")[0] if plat else None     # OS family only, no host details
    return out


def problems(inv: Dict[str, object], need_gui: bool = True) -> List[str]:
    """Blocking problems for this install (empty list = usable)."""
    out = []
    ver = tuple(int(p) for p in str(inv["python"]).split(".")[:2])
    if ver < MIN_PYTHON:
        out.append(f"Python {inv['python']} is older than the supported 3.11")
    if need_gui and not inv.get("pyqt5"):
        out.append("PyQt5 is not importable, so the desktop workspace will not start "
                   "(Debian: apt install python3-pyqt5; Windows: pip install PyQt5)")
    return out


def notes(inv: Dict[str, object]) -> List[str]:
    """Non-blocking remarks: unqualified combinations, missing optional parts."""
    out = []
    ver = tuple(int(p) for p in str(inv["python"]).split(".")[:2])
    if ver not in TARGET_PYTHONS:
        out.append(f"Python {ver[0]}.{ver[1]} is outside the target set (3.13, 3.11 fallback); "
                   "treat this install as offline-only and unqualified")
    if sys.platform.startswith("linux") and not inv.get("linuxcnc"):
        out.append("LinuxCNC Python bindings not found: offline programming only "
                   "(expected on a desktop; on the controller use a venv with --system-site-packages)")
    return out


def format_inventory(inv: Dict[str, object]) -> str:
    width = max(len(k) for k in inv)
    return "\n".join(f"{k:<{width}}  {'-' if v is None else v}" for k, v in inv.items())
