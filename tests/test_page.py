import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from project_log.__main__ import render


def test_note_text_cannot_end_the_script() -> None:
    nasty = {"text": "</script><script>alert(1)</script>\u2028&"}
    page = render(nasty)
    assert "alert(1)</script>" not in page
    embedded = page.split("const DATA = ")[1].split(";\n")[0]
    assert json.loads(embedded) == nasty


def test_hiding_on_the_page() -> None:
    node = shutil.which("node")
    if not node:
        if os.environ.get("CI"):
            pytest.fail("Node is needed to test the page's script")
        pytest.skip("Node isn't installed")
    command = [node, "--test", str(Path(__file__).with_name("page.test.mjs"))]
    done = subprocess.run(command, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr
