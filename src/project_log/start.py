"""Picks what to do first. Each slot answers one question, so a pick can always be explained."""

from datetime import date
from typing import Any

Candidate = dict[str, Any]


def start_here(projects: list[dict[str, Any]], today: date) -> dict[str, list[Candidate]]:
    """Candidates per slot, best first. The page shows the first one that isn't hidden,
    after sorting the ones made of parts by size.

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
    """One per project, in parts, because the page leaves hidden parts out of the count. It also
    puts the project with the most commits first."""
    found = []
    for project in projects:
        parts = [{"key": u["key"], "commits": u["commits"]} for u in project["unpushed"]]
        parts += [
            {"key": b["key"], "commits": b["unpushed"]}
            for b in project["branches"]
            if b["unpushed"]
        ]
        if parts:
            key = "unsaved|" + "|".join(sorted(part["key"] for part in parts))
            found.append(_pick(key, project, project["name"], "not pushed") | {"parts": parts})
    return found


def _waiting(projects: list[dict[str, Any]], today: date) -> list[Candidate]:
    # A branch touched today is still being worked on, not waiting.
    found = [
        (branch["commits"], branch["day"], branch, project)
        for project in projects
        for branch in project["branches"]
        if branch["touched"] < today.isoformat()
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
