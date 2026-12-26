"""The spec's rules, checked against real git repositories."""

import os
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from project_log import gitrepos
from project_log.__main__ import render
from project_log.build import collect, project_key
from project_log.config import Config, ConfigError, load
from project_log.gitrepos import plain_remote

TODAY = date(2026, 12, 25)


def texts(points: dict[str, Any]) -> tuple[str, list[str]]:
    return points["day"], [item["text"] for item in points["items"]]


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
    assert texts(project["next"]) == ("2026-12-21", ["basket"])
    assert [r["repo"] for r in project["noRemote"]] == ["shop", "shop-notes"]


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
    (dirty,) = data["projects"][0]["dirty"]
    assert (dirty["folder"], dirty["files"]) == ("app-wt", 1)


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
    # The clone's remote is the seed folder, so both are one project.
    (seed,) = data["projects"]
    assert len(seed["days"]["2026-12-24"]["commits"]) == 2
    (unpushed,) = seed["unpushed"]
    assert (unpushed["repo"], unpushed["branch"], unpushed["commits"]) == ("app", "main", 1)


def test_a_revert_that_is_not_merged_is_listed(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.commit(repo, "b", hour=11)
    box.git(repo, "switch", "-qc", "undo-b")
    box.git(repo, "revert", "--no-edit", "HEAD", when="2026-12-24T12:00:00+02:00")
    assert [b["name"] for b in box.project("app")["branches"]] == ["undo-b"]


def test_a_stack_whose_top_was_written_earlier(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a", "2026-12-19")
    box.git(repo, "switch", "-qc", "step-1")
    box.commit(repo, "b", "2026-12-24")
    box.git(repo, "switch", "-qc", "step-2")
    box.commit(repo, "c", "2026-12-20")
    branches = box.project("app")["branches"]
    assert [(b["name"], b["includes"]) for b in branches] == [("step-2", ["step-1"])]


def test_a_remote_with_another_name(box: Sandbox) -> None:
    repo = box.repo("app")
    box.git(".", "init", "-q", "--bare", "-b", "main", str(box.root.parent / "hub.git"))
    box.commit(repo, "a")
    box.git(repo, "remote", "add", "github", str(box.root.parent / "hub.git"))
    box.git(repo, "switch", "-qc", "feature")
    box.commit(repo, "b", hour=11)
    box.git(repo, "push", "-q", "github", "feature:main")
    assert box.project("app")["branches"] == []


def test_a_branch_squashed_in_another_clone(box: Sandbox) -> None:
    hub = str(box.root.parent / "hub.git")
    box.repo("seed")
    box.commit("seed", "a")
    box.git(".", "clone", "-q", "--bare", "seed", hub)
    for clone in ("one", "two"):
        box.git(".", "clone", "-q", hub, clone)
    box.git("one", "switch", "-qc", "feature")
    box.commit("one", "b", hour=11)
    box.commit("one", "c", hour=12)
    for file in "bc":
        (box.root / "two" / file).write_text(file, encoding="utf-8")
    box.commit("two", "c", hour=13)
    assert box.project("hub")["branches"] == []


def test_a_detached_worktree_and_its_commits(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "worktree", "add", "-q", "--detach", "../a-first")
    box.commit("a-first", "b", hour=11)
    project = box.project("app")
    assert [c["subject"] for c in project["days"]["2026-12-24"]["commits"]] == ["add b", "add a"]


def test_broken_git_settings_are_named(monkeypatch: pytest.MonkeyPatch, box: Sandbox) -> None:
    box.commit(box.repo("app"), "a")
    real = gitrepos.git

    def failing(repo: Path, *args: str) -> str:
        if args[0] == "config":
            raise gitrepos.GitError("bad config line 1", 128)
        return real(repo, *args)

    monkeypatch.setattr(gitrepos, "git", failing)
    data = box.collect()
    assert data["projects"] == []
    assert "bad config" in data["problems"][0]


def test_which_branches_could_be_cleaned_up(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a", "2026-11-01")
    box.git(repo, "branch", "merged")
    box.git(repo, "switch", "-qc", "step-1")
    box.commit(repo, "b", "2026-12-10")
    box.git(repo, "switch", "-qc", "step-2")
    box.commit(repo, "c", "2026-12-11")
    box.git(repo, "switch", "-qc", "forgotten", "main")
    box.commit(repo, "d", "2026-11-25")
    box.git(repo, "switch", "-q", "main")
    box.commit(repo, "e", "2026-12-24")
    box.git(repo, "branch", "fresh")
    box.git(repo, "worktree", "add", "-q", "../app-wt", "merged")
    project = box.project("app")
    assert {c["name"]: (c["why"], c["folder"]) for c in project["cleanup"]} == {
        "merged": ("its work is in main", "app-wt"),
        "step-1": ("its work is also in step-2", ""),
        "forgotten": ("not merged, look before deleting", ""),
    }


def two_clones(box: Sandbox) -> None:
    box.repo("seed")
    box.commit("seed", "a", "2026-11-01")
    box.git(".", "clone", "-q", "--bare", "seed", str(box.root.parent / "hub.git"))
    for clone in ("one", "two"):
        box.git(".", "clone", "-q", str(box.root.parent / "hub.git"), clone)


def test_an_amended_commit_in_a_clone_is_never_called_finished(box: Sandbox) -> None:
    two_clones(box)
    box.git("one", "switch", "-qc", "feature")
    box.commit("one", "b", "2026-11-02")
    box.git("one", "push", "-q", "origin", "feature:main")
    (box.root / "one" / "only-here").write_text("x", encoding="utf-8")
    box.git("one", "add", "-A")
    box.git("one", "commit", "-q", "--amend", "--no-edit", when="2026-11-03T10:00:00+02:00")
    project = box.project("hub")
    assert [b["name"] for b in project["branches"]] == ["feature"]
    assert [c["why"] for c in project["cleanup"]] == ["not merged, look before deleting"]


def test_work_inside_a_merge_commit_is_not_called_finished(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a", "2026-11-01")
    box.commit(repo, "b", "2026-11-02")
    box.git(repo, "switch", "-qc", "try", "main~1")
    box.git(repo, "merge", "-q", "--no-ff", "--no-commit", "main")
    box.commit(repo, "only-in-the-merge", "2026-11-03")
    (item,) = box.project("app")["cleanup"]
    assert "check its merges" in item["why"]


def test_a_clone_of_one_feature_branch_does_not_make_it_merged(box: Sandbox) -> None:
    two_clones(box)
    box.git("one", "switch", "-qc", "feature")
    box.commit("one", "b", "2026-12-01")
    box.git("one", "push", "-q", "origin", "feature")
    hub = str(box.root.parent / "hub.git")
    box.git(".", "clone", "-q", "--single-branch", "-b", "feature", hub, "only-feature")
    box.git("only-feature", "remote", "set-head", "origin", "-d")
    project = box.project("hub")
    assert [b["name"] for b in project["branches"]] == ["feature"]
    assert project["cleanup"] == []


def test_the_reason_says_only_what_is_proven(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a", "2026-10-01")
    for name in ("picked", "squashed"):
        box.git(repo, "switch", "-qc", name, "main")
        box.commit(repo, name, "2026-10-02")
    box.git(repo, "switch", "-qc", "base", "main")
    box.commit(repo, "first", "2026-10-03")
    box.git(repo, "switch", "-qc", "top")
    box.commit(repo, "second", "2026-10-04")
    box.git(repo, "switch", "-q", "main")
    (box.root / repo / "squashed").write_text("squashed", encoding="utf-8")
    box.git(repo, "add", "-A")
    box.git(repo, "commit", "-qm", "all at once", when="2026-10-05T10:00:00+02:00")
    box.git(repo, "cherry-pick", "picked", when="2026-10-06T10:00:00+02:00")
    why = {c["name"]: c["why"] for c in box.project("app")["cleanup"]}
    assert why["squashed"] == "the same files are in the history of main"
    assert why["picked"].startswith("the same changes, apart from spaces")
    assert why["base"] == "its work is also in top"
    assert why["top"] == "not merged and holds the work of base, look before deleting"


def test_a_branch_covered_in_another_clone_names_that_clone(box: Sandbox) -> None:
    two_clones(box)
    box.git("one", "switch", "-qc", "feature")
    box.commit("one", "b", "2026-12-01")
    box.git("two", "fetch", "-q", str(box.root / "one"), "feature:feature")
    box.commit("one", "c", "2026-12-02")
    (item,) = box.project("hub")["cleanup"]
    assert (item["repo"], item["why"]) == ("two", "its work is also in feature of one")


@pytest.mark.parametrize(("day", "listed"), [("2026-12-18", True), ("2026-12-19", False)])
def test_finished_branches_are_left_alone_for_a_week(box: Sandbox, day: str, listed: bool) -> None:
    repo = box.repo("app")
    box.commit(repo, "a", day)
    box.git(repo, "branch", "done")
    assert bool(box.project("app")["cleanup"]) is listed


def test_keys_change_with_the_item(box: Sandbox) -> None:
    box.repo("seed")
    box.commit("seed", "a", "2026-11-01")
    box.git(".", "clone", "-q", "seed", "app")

    def keys(kind: str) -> list[str]:
        return [item["key"] for item in box.project("seed")[kind]]

    box.commit("app", "b", "2026-12-01")
    (box.root / "app" / "x").write_text("x", encoding="utf-8")
    first = keys("unpushed"), keys("dirty")
    assert (keys("unpushed"), keys("dirty")) == first
    # Still one commit and one file, but others.
    (box.root / "app" / "x").rename(box.root / "app" / "y")
    box.git("app", "commit", "-q", "--amend", "-m", "again", when="2026-12-02T10:00:00+02:00")
    assert not set(first[0]) & set(keys("unpushed"))
    assert not set(first[1]) & set(keys("dirty"))


def test_a_branch_gets_another_key_when_its_status_changes(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a", "2026-10-01")
    box.git(repo, "switch", "-qc", "step-1")
    box.commit(repo, "b", "2026-10-02")
    box.git(repo, "switch", "-qc", "step-2")
    box.commit(repo, "c", "2026-10-03")
    inside = {c["name"]: c["key"] for c in box.project("app")["cleanup"]}
    box.git(repo, "switch", "-q", "main")
    box.git(repo, "branch", "-D", "step-2")
    alone = {c["name"]: c["key"] for c in box.project("app")["cleanup"]}
    assert inside["step-1"] != alone["step-1"]


def test_repositories_with_one_name_keep_their_own_keys(box: Sandbox) -> None:
    for place in ("work/app", "old/app"):
        box.commit(box.repo(place), "a")
    items = box.project("app")["noRemote"]
    assert sorted(i["repo"] for i in items) == ["old/app", "work/app"]
    assert len({i["key"] for i in items}) == 2


def test_no_main_branch_is_named(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "branch", "-m", "trunk")
    box.git(repo, "branch", "other")
    box.git(repo, "switch", "-q", "--detach")
    (problem,) = box.collect()["problems"]
    assert "no main branch" in problem


def test_a_subject_with_unusual_line_breaks(box: Sandbox) -> None:
    repo = box.repo("app")
    subject = "one\u2028two\x0cthree"
    box.git(repo, "commit", "-q", "--allow-empty", "-m", subject)
    data = box.collect()
    assert data["problems"] == []
    assert data["projects"][0]["days"]["2026-12-24"]["commits"][0]["subject"] == subject


def test_programs_named_by_a_repository_do_not_run(box: Sandbox) -> None:
    repo = box.repo("app")
    (box.root / repo / ".gitattributes").write_text("* filter=x\n", encoding="utf-8")
    box.commit(repo, "a")
    box.git(repo, "config", "filter.x.clean", "touch ran; cat")
    (box.root / repo / "a").write_text("changed", encoding="utf-8")
    assert "filter programs" in box.collect()["problems"][0]
    assert not (box.root / repo / "ran").exists()


def test_a_log_without_commits_and_a_repository_named_like_a_log(box: Sandbox) -> None:
    repo = box.repo("fresh")
    (box.root / repo / "DEVLOG.md").write_text("## 2026-12-24\n- x\n", encoding="utf-8")
    box.commit(box.repo("devlog"), "a")
    assert sorted(p["name"] for p in box.collect()["projects"]) == ["devlog", "fresh"]


def test_an_older_copy_of_a_log_does_not_replace_the_newer(box: Sandbox) -> None:
    repo = box.repo("app")
    log = box.root / repo / "DEVLOG.md"
    log.write_text("## 2026-12-22\n### Next\n- old\n", encoding="utf-8")
    box.commit(repo, "a")
    box.git(repo, "branch", "old")
    log.write_text("## 2026-12-23\n### Next\n- new\n\n" + log.read_text("utf-8"), "utf-8")
    box.commit(repo, "b")
    box.git(repo, "worktree", "add", "-q", "../app-old", "old")
    project = box.project("app")
    assert texts(project["next"]) == ("2026-12-23", ["new"])
    assert len(project["days"]["2026-12-22"]["log"]) == 1


def test_a_folder_log_and_entries_in_the_future(box: Sandbox) -> None:
    folder = box.root / "app" / "vault" / "Dev log"
    folder.mkdir(parents=True)
    (folder / "2026-12-24.md").write_text("# 2026-12-24\n## Next\n- go\n", encoding="utf-8")
    (folder / "2026-12-30.md").write_text("# 2026-12-30\n- later\n", encoding="utf-8")
    data = box.collect()
    assert data["projects"][0]["name"] == "app"
    assert texts(data["projects"][0]["next"]) == ("2026-12-24", ["go"])
    assert "future" in data["problems"][0]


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
    assert project_key("Paper Lantern_Workshop notes", {}) == "paper-lantern-workshop"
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


def marking_filter(box: Sandbox) -> tuple[Path, str]:
    """A filter program that leaves a file behind when git runs it."""
    marker = box.root.parent / "ran"
    return marker, f"touch '{marker.as_posix()}'; cat"


def filtered_repo(box: Sandbox, name: str) -> str:
    repo = box.repo(name)
    (box.root / repo / ".gitattributes").write_text("* filter=x\n", encoding="utf-8")
    box.commit(repo, "a")
    return repo


def test_a_submodules_filter_programs_do_not_run(box: Sandbox) -> None:
    filtered_repo(box, "../part")
    repo = box.repo("app")
    add = ["submodule", "add", "-q", "../../part", "part"]
    box.git(repo, "-c", "protocol.file.allow=always", *add)
    box.git(repo, "commit", "-qm", "add part")
    marker, program = marking_filter(box)
    box.git("app/part", "config", "filter.x.clean", program)
    (box.root / "app" / "part" / "a").write_text("b", encoding="utf-8")
    box.collect(depth=1)  # only the parent is read
    assert not marker.exists()
    data = box.collect()
    assert not marker.exists()
    (problem,) = data["problems"]
    assert "part" in problem and "filter programs" in problem


@pytest.mark.parametrize("how", ["config.worktree", "includeIf"])
def test_a_worktrees_own_filter_programs_do_not_run(box: Sandbox, how: str) -> None:
    repo = filtered_repo(box, "app")
    box.git(repo, "worktree", "add", "-q", "../app-wt", "-b", "side")
    marker, program = marking_filter(box)
    if how == "config.worktree":
        box.git(repo, "config", "extensions.worktreeConfig", "true")
        box.git("app-wt", "config", "--worktree", "filter.x.clean", program)
    else:
        extra = box.root.parent / "extra.config"
        box.git(repo, "config", "--file", str(extra), "filter.x.clean", program)
        box.git(repo, "config", "includeIf.onbranch:side.path", extra.as_posix())
    (box.root / "app-wt" / "a").write_text("b", encoding="utf-8")
    (box.root / repo / "new").write_text("x", encoding="utf-8")
    data = box.collect()
    assert not marker.exists()
    (problem,) = data["problems"]
    assert "app" in problem and "app-wt has its own filter programs" in problem
    # The other worktree is still checked.
    assert [d["folder"] for d in data["projects"][0]["dirty"]] == ["app"]


def test_the_users_own_filter_programs_still_run(
    monkeypatch: pytest.MonkeyPatch, box: Sandbox
) -> None:
    repo = filtered_repo(box, "app")
    marker, program = marking_filter(box)
    settings = box.root.parent / "global.config"
    box.git(repo, "config", "--file", str(settings), "filter.x.clean", program)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    (box.root / repo / "a").write_text("b", encoding="utf-8")
    data = box.collect()
    assert data["problems"] == []
    assert marker.exists()


def test_a_commit_without_a_readable_date_names_its_repository(box: Sandbox) -> None:
    box.commit(box.repo("good"), "a")
    repo = box.repo("broken")
    box.commit(repo, "a")
    tree = box.git(repo, "rev-parse", "HEAD^{tree}").strip()
    body = f"tree {tree}\nauthor Me <me@example.com> garbage +0200\n"
    body += "committer Me <me@example.com> 1700000000 +0200\n\nbad\n"
    (box.root.parent / "commit").write_bytes(body.encode())
    write = ["hash-object", "-t", "commit", "-w", "--literally", "../../commit"]
    box.git(repo, "update-ref", "refs/heads/main", box.git(repo, *write).strip())
    data = box.collect()
    assert [p["name"] for p in data["projects"]] == ["good"]
    (problem,) = data["problems"]
    assert "broken" in problem and "no readable date" in problem


def badly_named(path: Path) -> Path:
    """Renames to a name that isn't valid UTF-8."""
    try:
        return path.rename(path.with_name(os.fsdecode(path.name.encode() + b"-\xff")))
    except (OSError, UnicodeError):
        pytest.skip("this filesystem refuses such names")


def test_names_that_are_not_utf8_are_named_and_the_page_still_builds(box: Sandbox) -> None:
    box.commit(box.repo("good"), "a")
    box.commit(box.repo("bad"), "a")
    badly_named(box.root / "bad")
    (box.root / "notes").mkdir()
    (box.root / "notes" / "DEVLOG.md").write_text("## 2026-12-24\n- x\n", encoding="utf-8")
    badly_named(box.root / "notes")
    daily = box.root / "daily" / "Dev log"
    daily.mkdir(parents=True)
    (daily / "2026-12-24 topic.md").write_text("- x\n", encoding="utf-8")
    (daily / "2026-12-24 topic.md").rename(daily / os.fsdecode(b"2026-12-24 t\xff.md"))
    data = box.collect()
    render(data).encode()
    assert sorted(p["name"] for p in data["projects"]) == ["daily", "good"]
    assert len(data["problems"]) == 2
    assert all("valid UTF-8" in problem for problem in data["problems"])


def test_a_worktree_whose_name_is_not_utf8_is_named(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "worktree", "add", "-q", "../../away", "-b", "side")
    moved = badly_named(box.root.parent / "away")
    box.git(repo, "worktree", "repair", str(moved))
    data = box.collect()
    render(data).encode()
    (problem,) = data["problems"]
    assert "app" in problem and "valid UTF-8" in problem


def test_a_branch_amended_today_is_not_suggested_as_waiting(box: Sandbox) -> None:
    repo = box.repo("app")
    box.commit(repo, "a")
    box.git(repo, "switch", "-qc", "feature")
    box.commit(repo, "b", "2026-12-20")
    box.git(repo, "commit", "-q", "--amend", "--no-edit", when="2026-12-25T09:00:00+02:00")
    data = box.collect()
    assert data["projects"][0]["branches"][0]["day"] == "2026-12-20"
    assert data["start"]["Finish"] == []


def test_untitled_entries_of_one_day_in_two_worktrees_are_both_kept(box: Sandbox) -> None:
    repo = box.repo("app")
    log = box.root / repo / "DEVLOG.md"
    log.write_text("## 2026-12-24\n- shared\n", encoding="utf-8")
    box.commit(repo, "a")
    box.git(repo, "worktree", "add", "-q", "../app-wt", "-b", "side")
    other = box.root / "app-wt" / "DEVLOG.md"
    days = box.project("app")["days"]
    assert len(days["2026-12-24"]["log"]) == 1
    log.write_text("## 2026-12-24\n- here\n", encoding="utf-8")
    other.write_text("## 2026-12-24\n- there\n", encoding="utf-8")
    entries = box.project("app")["days"]["2026-12-24"]["log"]
    assert sorted(s["text"] for e in entries for s in e["sections"]) == ["- here", "- there"]


def test_a_titled_entry_edited_in_one_worktree_appears_once(box: Sandbox) -> None:
    repo = box.repo("app")
    log = box.root / repo / "DEVLOG.md"
    log.write_text("## 2026-12-24 - api\n- first\n", encoding="utf-8")
    box.commit(repo, "a")
    box.git(repo, "worktree", "add", "-q", "../app-wt", "-b", "side")
    other = box.root / "app-wt" / "DEVLOG.md"
    other.write_text("## 2026-12-24 - api\n- edited\n", encoding="utf-8")
    os.utime(log, (1, 1))
    (entry,) = box.project("app")["days"]["2026-12-24"]["log"]
    assert entry["sections"][0]["text"] == "- edited"
