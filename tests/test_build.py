"""The spec's rules, checked against real git repositories."""

import os
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from project_log.build import collect, project_key
from project_log.config import Config, ConfigError, load
from project_log.gitrepos import plain_remote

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


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path / "work")


def test_the_worked_example(box: Sandbox) -> None:
    shop, notes = box.repo("shop"), box.repo("shop-notes")
    for hour, file in enumerate("abc", 9):
        box.commit(shop, file, "2026-12-21", hour)
    (box.root / notes / "DEVLOG.md").write_text("## 2026-12-21\n### Next\n- basket\n", "utf-8")
    box.commit(notes, "x", "2026-12-20")
    box.git(shop, "switch", "-qc", "basket")
    box.commit(shop, "d", "2026-12-22")
    project = box.project("shop")
    assert len(project["days"]["2026-12-21"]["commits"]) == 3
    assert len(project["days"]["2026-12-21"]["log"]) == 1
    assert [(b["name"], b["commits"]) for b in project["branches"]] == [("basket", 1)]
    assert project["next"] == {"day": "2026-12-21", "items": ["basket"]}
    assert project["noRemote"] == ["shop", "shop-notes"]


def test_merged_rebased_and_split_branches_are_not_loose_ends(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "branch", "merged")
    box.git(repo, "switch", "-qc", "picked")
    box.commit(repo, "b", hour=11)
    box.git(repo, "switch", "-q", "main")
    box.commit(repo, "c", hour=12)
    box.git(repo, "cherry-pick", "picked")
    # The same files as main, reached in one commit instead of two.
    box.git(repo, "switch", "-qc", "split", "main~2")
    (box.root / repo / "b").write_text("b", encoding="utf-8")
    box.commit(repo, "c", hour=13)
    project = box.project("app")
    assert project["branches"] == []
    assert [c["subject"] for c in project["days"]["2026-12-24"]["commits"]].count("add b") == 1


def test_a_stacked_branch_is_listed_under_the_one_that_holds_it(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "switch", "-qc", "step-1")
    box.commit(repo, "b", hour=11)
    box.git(repo, "switch", "-qc", "step-2")
    box.commit(repo, "c", hour=12)
    box.git(repo, "branch", "backup/old")
    branches = box.project("app", ignore_branches=["backup/*"])["branches"]
    assert [(b["name"], b["includes"]) for b in branches] == [("step-2", ["step-1"])]


def test_worktrees_count_once_and_each_reports_its_own_changes(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "worktree", "add", "-q", "../app-wt", "-b", "side")
    (box.root / "app-wt" / "new").write_text("x", encoding="utf-8")
    data = box.collect()
    assert [p["name"] for p in data["projects"]] == ["app"]
    assert data["projects"][0]["dirty"] == [{"folder": "app-wt", "files": 1}]


def test_clones_of_one_remote_share_what_is_pushed_and_merged(box: Sandbox) -> None:
    box.repo("seed")
    box.commit("seed", "a")
    box.git(".", "clone", "-q", "--bare", "seed", str(box.root.parent / "shared.git"))
    for clone in ("one", "two"):
        box.git(".", "clone", "-q", str(box.root.parent / "shared.git"), clone)
    box.git("one", "switch", "-qc", "feature")
    box.commit("one", "b", hour=11)
    project = box.project("shared")
    assert [(b["name"], b["unpushed"]) for b in project["branches"]] == [("feature", 1)]
    box.git("one", "push", "-q", "origin", "feature:main", "feature")
    box.git("two", "pull", "-q")
    assert box.project("shared")["branches"] == []


def test_commits_not_pushed(box: Sandbox) -> None:
    box.repo("seed")
    box.commit("seed", "a")
    box.git(".", "clone", "-q", "seed", "app")
    box.commit("app", "b", hour=11)
    data = box.collect()
    app = next(p for p in data["projects"] if p["name"] == "app")
    assert app["unpushed"] == [{"repo": "app", "branch": "main", "commits": 1}]


def test_what_cannot_be_read_is_named(box: Sandbox) -> None:
    (box.root / "broken" / ".git").mkdir(parents=True)
    (box.root / "plain").mkdir()
    (box.root / "plain" / "DEVLOG.md").write_text("no dates", encoding="utf-8")
    box.repo("empty")
    data = box.collect()
    assert data["projects"] == []
    assert len(data["problems"]) == 2
    assert "broken" in data["problems"][0]
    assert "no dated entries" in data["problems"][1]


def test_other_peoples_repositories_are_left_out(box: Sandbox) -> None:
    repo = box.repo("theirs")
    box.git(repo, "commit", "-q", "--allow-empty", "--author=You <you@example.com>", "-m", "x")
    assert box.collect()["projects"] == []


def test_quiet_projects_and_the_days_kept(box: Sandbox) -> None:
    repo = box.repo("old")
    box.commit(repo, "a", "2026-12-10")
    assert box.project("old")["quiet"] is True
    assert box.project("old", quiet_after=15)["quiet"] is False
    assert box.project("old", days=15)["days"] == {}
    assert list(box.project("old", days=16)["days"]) == ["2026-12-10"]


def test_reading_changes_nothing_in_the_repository(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")

    def snapshot() -> dict[str, tuple[int, bytes]]:
        files = [p for p in (box.root / repo).rglob("*") if p.is_file()]
        return {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in files}

    (box.root / repo / "a").touch()
    before = snapshot()
    box.collect()
    assert snapshot() == before


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Me/App.git",
        "https://token@github.com/me/app",
        "git@github.com:me/app.git",
        "ssh://git@github.com:22/me/app.git/",
    ],
)
def test_every_spelling_of_a_remote_is_the_same(url: str) -> None:
    assert plain_remote(url) == "github.com/me/app"


def test_project_names_and_aliases() -> None:
    assert project_key("Clip Channel_Harness notes", {}) == "clip-channel-harness"
    assert project_key("App Data", {"app-data": "App"}) == "app"


def test_settings_are_checked(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    with pytest.raises(ConfigError, match="config.example.toml"):
        load(path)
    path.write_text('roots = ["~"]\nauthors = ["Me"]\nday = 3\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="day"):
        load(path)
    path.write_text('roots = ["~"]\nauthors = ["Me"]\ndays = 0\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="days"):
        load(path)
    path.write_text('roots = ["~"]\nauthors = ["Me"]\n', encoding="utf-8")
    assert load(path).authors == {"me"}


def test_the_example_settings_load() -> None:
    assert load(Path(__file__).parents[1] / "config.example.toml").days == 90
