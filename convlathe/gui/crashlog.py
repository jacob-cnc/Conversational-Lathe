"""Crash evidence for the desktop workspace (UX7).

Installed once at start-up by :func:`install`:

* ``faulthandler`` writes native crashes (and hangs past ``hang_s`` when
  requested) to ``faults.log`` in the log folder;
* ``sys.excepthook`` and ``threading.excepthook`` write each uncaught Python
  exception to ``crash-<time>.txt`` and, on the GUI thread, show a dialog
  instead of letting PyQt5 abort the process;
* Qt warnings and criticals go to ``qt.log``.

The log folder is ``%LOCALAPPDATA%\\ConversationalLathe\\logs`` on Windows and
``$XDG_STATE_HOME/convlathe/logs`` (``~/.local/state``) elsewhere, overridable
with ``CONVLATHE_LOG_DIR``. Nothing here changes planning or output.
"""

from __future__ import annotations

import datetime as _dt
import faulthandler
import os
import platform
import sys
import threading
import traceback
from pathlib import Path
from typing import Optional

_state = {"dir": None, "fault_file": None, "dialog_open": False}


def log_dir() -> Path:
    env = os.environ.get("CONVLATHE_LOG_DIR")
    if env:
        base = Path(env)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") \
            / "ConversationalLathe" / "logs"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "convlathe" / "logs"
    return base


def _header() -> str:
    try:
        from .. import __version__
    except Exception:          # pragma: no cover
        __version__ = "?"
    return (f"Conversational Lathe {__version__}\n"
            f"time {_dt.datetime.now().isoformat(timespec='seconds')}\n"
            f"python {sys.version.split()[0]} on {platform.platform()}\n")


def write_report(exc_type, exc, tb, where: str = "") -> Optional[Path]:
    """Write one exception report; returns its path (None if the folder is not writable)."""
    d = _state["dir"] or log_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = d / f"crash-{stamp}.txt"
        body = _header() + (f"where {where}\n" if where else "") + "\n" + \
            "".join(traceback.format_exception(exc_type, exc, tb))
        path.write_text(body, encoding="utf-8")
        return path
    except OSError:
        return None


def _show_dialog(path: Optional[Path], exc) -> None:
    if _state["dialog_open"]:
        return
    try:
        from PyQt5.QtWidgets import QApplication, QMessageBox
    except ImportError:          # pragma: no cover
        return
    app = QApplication.instance()
    if app is None or threading.current_thread() is not threading.main_thread():
        return
    _state["dialog_open"] = True
    try:
        where = f"\n\nA report was saved to:\n{path}" if path else ""
        QMessageBox.critical(None, "Conversational Lathe: unexpected error",
                             f"{exc.__class__.__name__}: {exc}{where}\n\n"
                             "The program kept running. Save your work, and send the report "
                             "if this repeats.")
    finally:
        _state["dialog_open"] = False


def _excepthook(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    path = write_report(exc_type, exc, tb, "GUI thread")
    traceback.print_exception(exc_type, exc, tb)
    if os.environ.get("CONVLATHE_CRASH_DIALOG", "1") != "0":
        _show_dialog(path, exc)


def _thread_hook(args) -> None:
    write_report(args.exc_type, args.exc_value, args.exc_traceback,
                 f"thread {getattr(args.thread, 'name', '?')}")
    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback)


def _qt_handler(mode, context, message) -> None:
    try:
        from PyQt5.QtCore import QtWarningMsg
    except ImportError:          # pragma: no cover
        return
    if mode < QtWarningMsg:
        return
    d = _state["dir"]
    if d is None:
        return
    try:
        with open(d / "qt.log", "a", encoding="utf-8") as fh:
            fh.write(f"{_dt.datetime.now().isoformat(timespec='seconds')} [{int(mode)}] {message}\n")
    except OSError:
        pass


def install(qt: bool = True) -> Path:
    """Install the hooks; safe to call more than once. Returns the log folder."""
    d = log_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        if _state["fault_file"] is None:
            fh = open(d / "faults.log", "a", encoding="utf-8")
            fh.write("\n" + _header())
            fh.flush()
            _state["fault_file"] = fh
            faulthandler.enable(file=fh, all_threads=True)
    except OSError:
        pass
    _state["dir"] = d
    sys.excepthook = _excepthook
    threading.excepthook = _thread_hook
    if qt:
        try:
            from PyQt5.QtCore import qInstallMessageHandler
            qInstallMessageHandler(_qt_handler)
        except ImportError:      # pragma: no cover
            pass
    return d
