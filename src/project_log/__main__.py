"""Builds the page: project-log [--open] [--serve]"""

import argparse
import contextlib
import io
import json
import os
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from .build import collect
from .config import ConfigError, load
from .serve import HOST, make_server
from .setup import write_config

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_CONFIG = ROOT / "config.toml"


def render(data: dict[str, Any]) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # Notes may contain "</script>", so no tag can be allowed to end the script early.
    for char in "<>&\u2028\u2029":
        text = text.replace(char, f"\\u{ord(char):04x}")
    before, after = (HERE / "page.html").read_text(encoding="utf-8").split("/*DATA*/null")
    return before + text + after


def build_page(config_path: Path, out: Path) -> tuple[dict[str, Any], str]:
    """Reads everything afresh, writes the page and returns its data and text."""
    config = load(config_path)
    now = datetime.now()
    data = collect(config, now.date()) | {"builtAt": now.strftime("%H:%M")}
    page = render(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Written beside the old page and swapped in, so a failed run leaves the old one.
    draft = out.with_suffix(".tmp")
    draft.write_text(page, encoding="utf-8")
    os.replace(draft, out)
    return data, page


def serve(config_path: Path, out: Path, port: int, open_it: bool) -> int:
    address = f"http://{HOST}:{port}/"
    try:
        server = make_server(lambda: build_page(config_path, out)[1], port)
    except OSError as error:
        print(f"Couldn't serve at {address}: {error.strerror or error}", file=sys.stderr)
        return 1
    with server:
        print(f"Refresh {address} to rebuild. Ctrl+C stops.", flush=True)
        if open_it:
            webbrowser.open(address)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        # Windows gives a redirected stream an encoding that can't hold every project's name.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(prog="project-log", description="Builds the project log page.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "index.html")
    parser.add_argument("--open", action="store_true", help="open the page when it is built")
    parser.add_argument("--serve", action="store_true", help="rebuild on every browser refresh")
    parser.add_argument("--port", type=int, default=8765, help="for --serve")
    args = parser.parse_args()
    try:
        # Without a terminal, such as at login, nobody can answer.
        if args.config == DEFAULT_CONFIG and not args.config.exists() and sys.stdin.isatty():
            write_config(args.config, ROOT / "config.example.toml", input)
        if args.serve:
            return serve(args.config, args.out, args.port, args.open)
        data, _ = build_page(args.config, args.out)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    for problem in data["problems"]:
        print(f"Couldn't read: {problem}")
    print(f"{len(data['projects'])} projects -> {args.out}")
    if args.open:
        webbrowser.open(args.out.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
