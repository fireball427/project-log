import json

from project_log.__main__ import render


def test_note_text_cannot_end_the_script() -> None:
    nasty = {"text": "</script><script>alert(1)</script>\u2028&"}
    page = render(nasty)
    assert "alert(1)</script>" not in page
    embedded = page.split("const DATA = ")[1].split(";\n")[0]
    assert json.loads(embedded) == nasty
