# Packaging (draft, unqualified)

The application is independent of the controller environment (A2). Two
install shapes, neither verified on the target yet (P1 runtime matrix):

* **Linux controller host (Debian 13 / Python 3.13, fallback Debian 12 / 3.11).**
  Use the system interpreter with Debian's PyQt5 (`apt install python3-pyqt5`)
  and install the package without dependencies:
  `python3 -m pip install --user --no-deps -e .` then copy
  `convlathe.desktop` to `~/.local/share/applications/`. The core needs only
  the standard library, so planning, posting and replay work headless.
* **Windows offline CAM.** A venv per user with PyQt5 from PyPI; see
  `convlathe.bat`.

Record the interpreter, PyQt5 and package revisions with any evidence. A
package change invalidates dependent evidence (A2 runtime baseline).
