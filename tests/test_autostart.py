import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "autostart.sh"


@pytest.mark.skipif(sys.platform == "win32", reason="autostart.sh is for Linux")
def test_removing_finishes_when_systemctl_fails(tmp_path: Path) -> None:
    systemctl = tmp_path / "bin" / "systemctl"
    systemctl.parent.mkdir()
    systemctl.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    systemctl.chmod(0o755)
    left = [
        tmp_path / "config" / "autostart" / "project-log.desktop",
        tmp_path / "data" / "applications" / "project-log.desktop",
    ]
    for file in left:
        file.parent.mkdir(parents=True)
        file.touch()
    # Everything the script touches is inside tmp_path, so the real login is left alone.
    env = os.environ | {
        "HOME": str(tmp_path),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "PATH": f"{systemctl.parent}{os.pathsep}{os.environ['PATH']}",
    }
    command = ["sh", str(SCRIPT), "--remove"]
    done = subprocess.run(command, env=env, capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "Removed.\n")
    assert not any(file.exists() for file in left)
