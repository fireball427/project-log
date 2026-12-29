"""Real git repositories in a temporary folder, for the tests."""

import os
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

from project_log.build import collect
from project_log.config import Config

TODAY = date(2026, 12, 25)


class Sandbox:
    def __init__(self, root: Path) -> None:
        self.root = root

    def git(self, folder: str, *args: str, when: str = "2026-12-24T10:00:00+02:00") -> str:
        env = os.environ | {
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        identity = ["-c", "user.name=Me", "-c", "user.email=me@example.com"]
        command = ["git", *identity, "-C", str(self.root / folder), *args]
        return subprocess.run(command, env=env, check=True, capture_output=True, text=True).stdout

    def repo(self, name: str) -> str:
        (self.root / name).mkdir(parents=True)
        self.git(name, "init", "-q", "-b", "main")
        return name

    def commit(self, repo: str, file: str, day: str = "2026-12-24", hour: int = 10) -> None:
        (self.root / repo / file).write_text(file, encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", f"add {file}", when=f"{day}T{hour:02}:00:00+02:00")

    def collect(self, **settings: Any) -> dict[str, Any]:
        config = Config([self.root], {"me"}, **settings)
        return collect(config, TODAY, say=lambda _: None)

    def project(self, name: str, **settings: Any) -> dict[str, Any]:
        found = [p for p in self.collect(**settings)["projects"] if p["name"] == name]
        assert len(found) == 1
        project: dict[str, Any] = found[0]
        return project
