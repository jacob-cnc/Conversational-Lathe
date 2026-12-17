# Installing Conversational Lathe

Conversational Lathe is a pure-Python application: a standard-library core
(plan, post, replay, setup sheets) plus an optional PyQt5 desktop workspace.
It installs per user, needs no administrator rights for the application itself,
and never modifies the LinuxCNC configuration.

| Target | Interpreter | Qt | Status |
|---|---|---|---|
| Lathe PC, Debian 13, LinuxCNC 2.9.10 | system Python 3.13 | Debian `python3-pyqt5` | primary target, unverified |
| Lathe PC fallback, Debian 12, LinuxCNC 2.9.6 | system Python 3.11 | Debian `python3-pyqt5` | fallback, unverified |
| Windows 10/11 desktop (offline CAM) | python.org Python 3.13 (3.11 accepted) | PyQt5 wheels from PyPI | unverified |

Nothing is qualified yet. Record `convlathe doctor --json` with any evidence:
an interpreter, PyQt5 or package change invalidates dependent evidence
(see [qualification](build/qualification.md)).

## Lathe PC (Debian)

### 1. Debian packages (once)

```bash
sudo apt install python3-venv python3-pyqt5
```

Add `python3-setuptools` only if you install from a git checkout instead of a
release bundle. Use the system `/usr/bin/python3`; do not install PyQt5 with pip
on the controller.

### 2. Install

From a release bundle (no network needed):

```bash
unzip convlathe-0.3.0.dev0-bundle.zip -d convlathe-bundle
sh convlathe-bundle/linux/install.sh
```

From a git checkout:

```bash
git clone https://github.com/jacob-cnc/Conversational-Lathe.git
sh Conversational-Lathe/packaging/linux/install.sh            # snapshot install
sh Conversational-Lathe/packaging/linux/install.sh --editable # follows git pull
```

The script creates:

| Path | Contents |
|---|---|
| `~/.local/share/convlathe/venv` | venv on the system Python with `--system-site-packages`, so Debian's PyQt5 and LinuxCNC's `linuxcnc` module are used unchanged |
| `~/.local/bin/convlathe`, `convlathe-gui` | launchers |
| `~/.local/share/applications/convlathe.desktop` | menu entry "Conversational Lathe" (Engineering) |
| `~/.local/share/convlathe/install-record.json` | `convlathe doctor --json` at install time |

It rebuilds the venv every run, so rerunning it is the upgrade path, including
after the Debian 12 → 13 migration. pip runs with `--no-deps --no-index`, so it
never reaches the network.

Options: `--headless` (no PyQt5 check, no menu entry), `--no-desktop`,
`--from FILE.whl`, `--python /path/to/python3`. Set `CONVLATHE_PREFIX` to
install somewhere other than `~/.local`.

### 3. Check

```bash
convlathe doctor
```

On the controller this should list Python 3.13 (or 3.11), PyQt5 5.15.x and a
`linuxcnc` entry. A missing `linuxcnc` entry is expected on a desktop and means
offline programming only.

### Remove

```bash
sh convlathe-bundle/linux/uninstall.sh
```

Jobs, NGC files and the recovery folder `~/.convlathe` are kept.

## Windows desktop

1. Install Python 3.13 from python.org with the **py launcher** option ticked.
2. In PowerShell, from the unzipped bundle or a checkout:

   ```powershell
   powershell -ExecutionPolicy Bypass -File windows\install.ps1             # bundle
   powershell -ExecutionPolicy Bypass -File packaging\windows\install.ps1   # checkout
   ```

   Add `-DesktopShortcut` for a desktop icon or `-Editable` for development
   from a checkout. Without a network, build the bundle with `--windows-qt`
   (see below); the script then installs PyQt5 from its `wheels` folder.

The script creates `%LOCALAPPDATA%\ConversationalLathe\venv`, a Start menu entry
that opens no console window, and `install-record.json` next to the venv.
Command line: `%LOCALAPPDATA%\ConversationalLathe\venv\Scripts\convlathe.exe`.
Remove with `windows\uninstall.ps1`; `%USERPROFILE%\.convlathe` is kept.

## Building a release bundle

From the root of a clean checkout on any machine with network access:

```bash
python packaging/make_bundle.py               # Linux + Windows scripts and the wheel
python packaging/make_bundle.py --windows-qt  # also PyQt5 wheels for offline Windows
```

This writes `dist/convlathe-<version>-bundle.zip`. `BUILD.txt` inside records
the source revision and the wheel's SHA-256. Copy the zip to the lathe PC by USB
or network share.

## Data locations

| | Linux | Windows |
|---|---|---|
| Recovery and settings | `~/.convlathe` | `%USERPROFILE%\.convlathe` |
| Override | `CONVLATHE_HOME=/path` | `set CONVLATHE_HOME=...` |

Jobs (`.json`) and programs (`.ngc`) are saved wherever you choose. The
application does not register `.json` files; open jobs from the File menu or
pass a path to `convlathe-gui`.
