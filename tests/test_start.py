from datetime import date
from typing import Any

from project_log.start import start_here

TODAY = date(2026, 12, 25)


def project(name: str, **facts: Any) -> dict[str, Any]:
    empty = {"quiet": False, "branches": [], "unpushed": [], "noRemote": [], "next": None}
    return {"id": name, "name": name} | empty | facts


def branch(
    name: str, commits: int, day: str, unpushed: int = 0, touched: str = ""
) -> dict[str, Any]:
    facts = {"commits": commits, "day": day, "touched": touched or day, "unpushed": unpushed}
    return {"key": name, "name": name} | facts


def picked(projects: list[dict[str, Any]], slot: str) -> list[str]:
    return [candidate["text"] for candidate in start_here(projects, TODAY)[slot]]


def test_what_could_be_lost_comes_in_order_of_risk() -> None:
    projects = [
        project("app", unpushed=[{"key": "u", "commits": 1}], branches=[branch("b", 4, "", 3)]),
        project("alone", noRemote=[{"key": "k", "repo": "data"}]),
        project("old", noRemote=[{"key": "k", "repo": "old-data"}], quiet=True),
    ]
    assert picked(projects, "Protect") == ["data", "app", "old-data"]
    # In parts, so the page can leave out the hidden ones.
    unsaved = start_here(projects, TODAY)["Protect"][1]
    assert unsaved["parts"] == [{"key": "u", "commits": 1}, {"key": "b", "commits": 3}]


def test_the_biggest_branch_that_is_waiting_comes_first() -> None:
    branches = [
        branch("small", 2, "2026-12-20"),
        branch("big", 9, "2026-12-14"),
        branch("in-hand", 50, "2026-12-25"),
    ]
    quiet = project("old", branches=[branch("ancient", 99, "2026-01-01")], quiet=True)
    assert picked([project("app", branches=branches), quiet], "Finish") == [
        "big in app",
        "small in app",
    ]


def test_a_branch_rebased_today_is_not_waiting() -> None:
    branches = [branch("rebased", 2, "2026-12-20", touched="2026-12-25")]
    assert picked([project("app", branches=branches)], "Finish") == []


def test_continue_follows_the_project_worked_on_last() -> None:
    def steps(*names: str) -> dict[str, Any]:
        return {"day": "2026-12-24", "items": [{"key": n, "text": n} for n in names]}

    projects = [
        project("no-log"),
        project("a", next=steps("1", "2")),
        project("b", next=steps("3")),
    ]
    assert picked(projects, "Continue") == ["1", "2", "3"]


def test_nothing_to_suggest() -> None:
    assert start_here([], TODAY) == {"Protect": [], "Finish": [], "Continue": []}
