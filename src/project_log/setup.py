"""The first run: asks for the two settings that have no default, and writes config.toml."""

import json
from collections.abc import Callable
from pathlib import Path

from .config import ConfigError
from .gitrepos import GitError, git

USUAL_FOLDERS = ("dev", "projects", "Projects", "code", "Code", "src", "repos", "source/repos")


def _git_names() -> list[str]:
    names = []
    for key in ("user.name", "user.email"):
        try:
            name = git(Path.home(), "config", "--get", key).strip()
        except (GitError, OSError):
            continue  # not set, or git isn't there, which the build itself reports
        if name:
            names.append(name)
    return names


def _ask_folder(ask: Callable[[str], str]) -> str:
    usual = next((f"~/{name}" for name in USUAL_FOLDERS if (Path.home() / name).is_dir()), "")
    while True:
        hint = f" [{usual}]" if usual else ""
        answer = ask(f"Which folder holds your projects?{hint} ").strip().strip("\"'") or usual
        if not answer:
            continue
        # A relative path would change its meaning with the folder the command is run from.
        try:
            folder = Path(answer).expanduser().absolute()
        except RuntimeError:  # ~name, when there is no such user
            folder = Path(answer)
        if folder.is_dir():
            return answer if answer.startswith("~") else str(folder)
        print(f"There is no folder {folder}.")


def _ask_names(ask: Callable[[str], str]) -> list[str]:
    while True:
        name = ask("Which name or email do your commits carry? ").strip()
        if name:
            return [name]


def _list(values: list[str]) -> str:
    # JSON strings are valid in TOML too, as long as other alphabets aren't escaped.
    return json.dumps(values, ensure_ascii=False)


def write_config(path: Path, example: Path, ask: Callable[[str], str]) -> None:
    """Writes the example with the answers filled in, so its comments explain the other settings."""
    print(
        f"First run: two settings are needed. They are kept in {path}, where you can change them."
    )
    try:
        roots = [_ask_folder(ask)]
        authors = _git_names()
        if authors:
            print(f"Your commits are found by: {', '.join(authors)} (from git's settings)")
        else:
            authors = _ask_names(ask)
    except (EOFError, KeyboardInterrupt):
        raise ConfigError("\nStopped. Nothing was written.") from None
    text = example.read_text(encoding="utf-8")
    for before, after in {
        'roots = ["~/dev"]': f"roots = {_list(roots)}",
        'authors = ["Your Name"]': f"authors = {_list(authors)}",
    }.items():
        if before not in text:
            raise ConfigError(f"{example} was changed. Copy it to {path} and fill it in yourself.")
        text = text.replace(before, after)
    # "x" refuses to replace a file that appeared in the meantime.
    with path.open("x", encoding="utf-8") as file:
        file.write(text)
