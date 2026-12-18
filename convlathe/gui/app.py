"""Entry point: ``python -m convlathe.gui.app [job.json]``.

Start-up order: crash evidence first (UX7), then the Windows application
identity (UX22: a stable AppUserModelID so the taskbar groups and pins the
app, not ``pythonw.exe``), then the theme (UX20) and the window.
"""

from __future__ import annotations

import sys
from pathlib import Path

APP_USER_MODEL_ID = "jacob-cnc.ConversationalLathe"     # also written onto the shortcuts
RESOURCES = Path(__file__).resolve().parent / "resources"


def set_app_identity() -> None:
    """Windows: group, pin and relaunch under our own AppUserModelID."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:          # pragma: no cover - best effort
        pass


def app_icon():
    from PyQt5.QtGui import QIcon
    icon = QIcon()
    for name in ("convlathe.ico", "convlathe.png"):
        p = RESOURCES / name
        if p.exists():
            icon.addFile(str(p))
    return icon


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    try:
        from PyQt5.QtCore import QSettings, Qt
        from PyQt5.QtWidgets import QApplication
    except ImportError:
        print("PyQt5 is not installed: pip install 'conversational-lathe[gui]'", file=sys.stderr)
        return 2
    from . import crashlog, theme
    crashlog.install()
    set_app_identity()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication.instance() or QApplication(argv)
    # display workers (refinement, progressive stock) are pure Python: hand the
    # GIL back to the GUI thread every 1 ms instead of 5 so painting, which
    # re-enters Python many times per frame, is not starved (Preview E probe:
    # ~44 -> ~52 frames/s while stock replays)
    sys.setswitchinterval(0.001)
    app.setApplicationName("Conversational Lathe")
    app.setOrganizationName("jacob-cnc")
    app.setDesktopFileName("convlathe")              # Linux/Wayland app id = convlathe.desktop
    app.setWindowIcon(app_icon())
    from .main_window import APP_NAME, APP_ORG, MainWindow
    settings = QSettings(APP_ORG, APP_NAME)
    theme.apply(app, str(settings.value("theme", "dark") or "dark"),
                str(settings.value("type_scale", "standard") or "standard"))
    win = MainWindow(settings=settings)
    win.setWindowIcon(app.windowIcon())
    paths = [a for a in argv[1:] if not a.startswith("-")]
    win.show()
    if paths:
        win.open_path(paths[0])
    else:
        win.offer_recovery()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
