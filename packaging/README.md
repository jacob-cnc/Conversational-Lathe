# Packaging

Install instructions for users are in [docs/install.md](../docs/install.md).

| Path | Purpose |
|---|---|
| `linux/install.sh` | Per-user install on Debian: venv on the system Python with `--system-site-packages` (Debian PyQt5 + LinuxCNC bindings), launchers in `~/.local/bin`, menu entry. Offline. |
| `linux/uninstall.sh` | Removes the above; keeps `~/.convlathe` |
| `linux/convlathe.desktop.in` | Menu entry template (`@BINDIR@` filled in by the installer) |
| `windows/install.ps1` | Per-user venv in `%LOCALAPPDATA%\ConversationalLathe`, PyQt5 from PyPI or a wheelhouse, Start menu shortcut |
| `windows/uninstall.ps1`, `windows/convlathe.bat` | Removal and a console launcher |
| `make_bundle.py` | Builds `dist/convlathe-<version>-bundle.zip`: wheel + both installers + INSTALL.md + BUILD.txt (revision, wheel SHA-256); `--windows-qt` adds PyQt5 wheels |

Conventions:

* The version lives only in `convlathe/__init__.py`; `pyproject.toml` reads it.
* The core has no dependencies; `gui` is the only extra. Keep it that way so the
  controller install never needs the network.
* `convlathe doctor --json` is the runtime inventory for evidence records.
  The installers save it as `install-record.json`.
* `.gitattributes` pins LF for shell scripts and CRLF for PowerShell/batch.

Not done yet: a Debian `.deb`, a LinuxCNC menu or GUI button that launches the
workspace from the controller screen, and a signed Windows installer. None is
needed for the per-user installs above.
