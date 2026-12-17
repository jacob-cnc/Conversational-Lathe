"""Light install checks: doctor output, version, script syntax, pyproject."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from convlathe import __version__
from convlathe import environment as env
from convlathe.cli import main

ROOT = Path(__file__).resolve().parents[2]


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_doctor_json_headless(capsys):
    rc = main(["doctor", "--json", "--headless"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["problems"] == []
    inv = out["inventory"]
    for key in ("convlathe", "python", "python_executable", "pyqt5", "linuxcnc", "data_dir"):
        assert key in inv
    assert inv["convlathe"] == __version__


def test_problems_flag_old_python_and_missing_qt():
    inv = {"python": "3.10.4", "pyqt5": None}
    bad = env.problems(inv)
    assert len(bad) == 2
    assert env.problems({"python": "3.13.1", "pyqt5": "5.15.11"}) == []


def test_pyproject_entry_points_and_version():
    tomllib = pytest.importorskip("tomllib")
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    proj = data["project"]
    assert proj["requires-python"] == ">=3.11"  # Debian 12 fallback interpreter
    assert proj["dependencies"] == []  # core is stdlib only
    assert proj["scripts"]["convlathe"] == "convlathe.cli:main"
    assert proj["gui-scripts"]["convlathe-gui"] == "convlathe.gui.app:main"
    assert data["tool"]["setuptools"]["dynamic"]["version"]["attr"] == "convlathe.__version__"


@pytest.mark.skipif(shutil.which("sh") is None or sys.platform == "win32", reason="POSIX shell")
@pytest.mark.parametrize("script", ["install.sh", "uninstall.sh"])
def test_linux_scripts_parse(script):
    path = ROOT / "packaging" / "linux" / script
    assert b"\r\n" not in path.read_bytes()  # CRLF would break the lathe PC
    subprocess.run(["sh", "-n", str(path)], check=True)
