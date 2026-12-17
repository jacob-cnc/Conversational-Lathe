"""Entry point: ``python -m convlathe.gui.app [job.json]``."""

from __future__ import annotations

import sys


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    try:
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QApplication
    except ImportError:
        print("PyQt5 is not installed: pip install 'conversational-lathe[gui]'", file=sys.stderr)
        return 2
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Conversational Lathe")
    from .main_window import MainWindow
    win = MainWindow()
    paths = [a for a in argv[1:] if not a.startswith("-")]
    win.show()
    if paths:
        win.open_path(paths[0])
    else:
        win.offer_recovery()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
