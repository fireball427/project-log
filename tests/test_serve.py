"""Refreshing the served page rebuilds it."""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path

from test_build import Sandbox

from project_log.__main__ import build_page
from project_log.serve import make_server


@contextmanager
def serving(build: Callable[[], str]) -> Iterator[int]:
    server = make_server(build, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


def get(port: int, path: str = "/", host: str = "") -> tuple[int, str]:
    connection = HTTPConnection("127.0.0.1", port, timeout=30)
    connection.request("GET", path, headers={"Host": host or f"127.0.0.1:{port}"})
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    return response.status, body


def test_a_refresh_shows_new_work(tmp_path: Path) -> None:
    box = Sandbox(tmp_path / "work")
    repo = box.repo("shop")
    box.commit(repo, "basket")
    config = tmp_path / "config.toml"
    config.write_text(f"roots = ['{box.root}']\nauthors = ['me']\ndays = 36500\n", "utf-8")
    out = tmp_path / "out" / "index.html"
    with serving(lambda: build_page(config, out)[1]) as port:
        assert "add checkout" not in get(port)[1]
        box.commit(repo, "checkout")
        assert "add checkout" in get(port)[1]
    assert "add checkout" in out.read_text("utf-8")


def test_only_the_page_is_served_and_only_to_this_machine() -> None:
    with serving(lambda: "private notes") as port:
        assert get(port, host=f"localhost:{port}") == (200, "private notes")
        assert get(port, "/config.toml")[0] == 404
        # A web page that points its own domain name at 127.0.0.1 must not read the notes.
        status, body = get(port, host=f"evil.example:{port}")
        assert status == 403
        assert "private" not in body


def test_a_failed_rebuild_says_why_instead_of_showing_an_old_page() -> None:
    def broken() -> str:
        raise ValueError("config.toml isn't valid <TOML>")

    with serving(broken) as port:
        status, body = get(port)
    assert status == 500
    assert "isn't valid &lt;TOML&gt;" in body.replace("&#x27;", "'")
