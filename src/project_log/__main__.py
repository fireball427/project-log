"""Builds the page: python -m project_log [--open]"""

import argparse
import json
import os
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from .build import collect
from .config import ConfigError, load

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def render(data: dict[str, Any]) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # Notes may contain "</script>", so no tag can be allowed to end the script early.
    for char in "<>&\u2028\u2029":
        text = text.replace(char, f"\\u{ord(char):04x}")
    before, after = (HERE / "page.html").read_text(encoding="utf-8").split("/*DATA*/null")
    return before + text + after


def main() -> int:
    parser = argparse.ArgumentParser(prog="project-log", description="Builds the project log page.")
    parser.add_argument("--config", type=Path, default=ROOT / "config.toml")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "index.html")
    parser.add_argument("--open", action="store_true", help="open the page when it is built")
    args = parser.parse_args()
    try:
        config = load(args.config)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    now = datetime.now()
    data = collect(config, now.date()) | {"builtAt": now.strftime("%H:%M")}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Written beside the old page and swapped in, so a failed run leaves the old one.
    draft = args.out.with_suffix(".tmp")
    draft.write_text(render(data), encoding="utf-8")
    os.replace(draft, args.out)
    for problem in data["problems"]:
        print(f"Couldn't read: {problem}")
    print(f"{len(data['projects'])} projects -> {args.out}")
    if args.open:
        webbrowser.open(args.out.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
