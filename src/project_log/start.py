"""Picks what to do first. Each slot answers one question, so a pick can always be explained."""

from datetime import date
from typing import Any

Candidate = dict[str, str]


def start_here(projects: list[dict[str, Any]], today: date) -> dict[str, list[Candidate]]:
    """Candidates per slot, best first. The page shows the first one that isn't hidden.

    `projects` come with the one worked on last first.
    """
    active = [p for p in projects if not p["quiet"]]
    quiet = [p for p in projects if p["quiet"]]
    return {
        "Protect": _only_here(active) + _not_pushed(active) + _only_here(quiet),
        "Finish": _waiting(active, today),
        "Continue": _next_steps(active),
    }


def _pick(key: str, project: dict[str, Any], text: str, note: str, day: str = "") -> Candidate:
    return {"key": key, "project": project["id"], "text": text, "note": note, "day": day}


def _only_here(projects: list[dict[str, Any]]) -> list[Candidate]:
    return [
        _pick(item["key"], project, item["repo"], "exists only on this PC")
        for project in projects
        for item in project["noRemote"]
    ]


def _not_pushed(projects: list[dict[str, Any]]) -> list[Candidate]:
    counted = [
        (sum(u["commits"] for u in p["unpushed"]) + sum(b["unpushed"] for b in p["branches"]), p)
        for p in projects
    ]
    return [
        _pick(f"unsaved|{p['id']}|{count}", p, p["name"], f"{count} commits not pushed")
        if count > 1
        else _pick(f"unsaved|{p['id']}|1", p, p["name"], "1 commit not pushed")
        for count, p in sorted(counted, key=lambda c: c[0], reverse=True)
        if count
    ]


def _waiting(projects: list[dict[str, Any]], today: date) -> list[Candidate]:
    # A branch touched today is still being worked on, not waiting.
    found = [
        (branch["commits"], branch["day"], branch, project)
        for project in projects
        for branch in project["branches"]
        if branch["day"] < today.isoformat()
    ]
    found.sort(key=lambda f: (f[0], f[1]), reverse=True)
    return [
        _pick(
            branch["key"],
            project,
            f"{branch['name']} in {project['name']}",
            f"{commits} commits not merged" if commits > 1 else "1 commit not merged",
            day,
        )
        for commits, day, branch, project in found
    ]


def _next_steps(projects: list[dict[str, Any]]) -> list[Candidate]:
    return [
        _pick(item["key"], project, item["text"], project["name"], project["next"]["day"])
        for project in projects
        if project["next"]
        for item in project["next"]["items"]
    ]
