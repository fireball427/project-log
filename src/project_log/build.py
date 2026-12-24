"""Joins repositories and dev logs into projects, as plain data for the page."""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import Config
from .devlogs import NEXT, OPEN, Entry, latest, parse_log, valid_day
from .gitrepos import Commit, GitError, Repo, common_dir, find_places, read_repo

# Folders that only hold notes inside a project, so they never name one.
GENERIC = {"vault", "docs", "doc", "notes"}


def project_key(name: str, aliases: dict[str, str]) -> str:
    def plain(text: str) -> str:
        return re.sub(r"[\s_-]+", "-", text.lower()).strip("-")

    known = {plain(old): plain(new) for old, new in aliases.items()}
    key = plain(name)
    key = known.get(key, key)
    key = re.sub(r"-notes$", "", key)
    return known.get(key, key)


def unique_commits(commits: list[Commit]) -> list[Commit]:
    """Newest first. A rebased or cherry-picked copy keeps its time and subject."""
    seen: set[tuple[datetime, str]] = set()
    kept = []
    for commit in commits:
        mark = datetime.fromisoformat(commit.when), commit.subject
        if mark not in seen:
            seen.add(mark)
            kept.append(commit)
    return sorted(kept, key=lambda c: datetime.fromisoformat(c.when), reverse=True)


def join_clones(repos: list[Repo]) -> dict[Path, str]:
    """Names each repository's project. Clones of one remote share a name and what they know:
    work merged or pushed in one clone isn't unfinished in another."""
    called = {repo.path: repo.name for repo in repos}
    by_remote: dict[str, list[Repo]] = {}
    for repo in repos:
        if repo.remote:
            by_remote.setdefault(repo.remote, []).append(repo)
    for remote, clones in by_remote.items():
        if len(clones) == 1:
            continue
        in_main = set().union(*(c.in_main for c in clones))
        on_remote = set().union(*(c.on_remote for c in clones))
        listed: set[str] = set()
        for clone in clones:
            called[clone.path] = remote.split("/")[-1]
            clone.base_unpushed -= on_remote
            clone.branches = [
                b for b in clone.branches if b.tip not in in_main and b.tip not in listed
            ]
            listed |= {b.tip for b in clone.branches}
            for branch in clone.branches:
                branch.unpushed = len(branch.new - on_remote)
    return called


def read_log(path: Path) -> list[Entry]:
    def text(file: Path) -> str:
        return file.read_text(encoding="utf-8-sig", errors="replace")

    if path.is_file():
        return parse_log(text(path))
    entries = []
    for file in path.glob("*.md"):
        day = file.stem[:10]
        if valid_day(day):
            found = parse_log(text(file), day)
            found[0].title = found[0].title or file.stem[10:].strip(" -_")
            entries += found
    return sorted(entries, key=lambda e: e.day, reverse=True)


def collect(config: Config, today: date, say: Callable[[str], None] = print) -> dict[str, Any]:
    folders, log_paths, problems = find_places(config.roots, config.depth, config.ignore)

    def shared(folder: Path) -> Path | str:
        try:
            return common_dir(folder)
        except (GitError, OSError) as error:
            return f"{folder}: {error}"

    def read(pair: tuple[Path, Path]) -> Repo | None | str:
        try:
            return read_repo(pair[1], pair[0], config.authors, config.ignore_branches)
        except (GitError, OSError, ValueError) as error:
            return f"{pair[1]}: {error}"

    with ThreadPoolExecutor(8) as pool:
        commons = dict(zip(folders, pool.map(shared, folders), strict=True))
        first: dict[Path, Path] = {}
        for folder, common in commons.items():
            if isinstance(common, str):
                problems.append(common)
            else:
                first.setdefault(common, folder)
        results = dict(zip(first, pool.map(read, first.items()), strict=True))

    problems += [result for result in results.values() if isinstance(result, str)]
    found = [result for result in results.values() if isinstance(result, Repo)]
    called = join_clones(found)
    repos: dict[str, list[Repo]] = {}
    for repo in found:
        repos.setdefault(project_key(called[repo.path], config.aliases), []).append(repo)
    others = sorted(p.name for c, p in first.items() if results[c] is None)
    if others:
        say(f"Left out, no commits by you: {', '.join(others)}")

    logs: dict[str, list[Entry]] = {}
    names: dict[str, str] = {}
    # A log tracked in git appears once per worktree. Only the newest copy counts.
    copies: dict[tuple[Path, Path], Path] = {}
    for path in log_paths:
        owner = next((p for p in path.parents if p in commons), None)
        common = commons[owner] if owner else ""
        if owner and isinstance(common, Path):
            if results.get(common) is None:
                continue
            spot = common, path.relative_to(owner)
        else:
            spot = path, Path()
        if spot not in copies or path.stat().st_mtime > copies[spot].stat().st_mtime:
            copies[spot] = path
    for (place, _), path in copies.items():
        home = results.get(place)
        if isinstance(home, Repo):
            name = called[home.path]
        else:
            name = next((p.name for p in path.parents if p.name.lower() not in GENERIC), path.name)
        try:
            entries = read_log(path)
        except OSError as error:
            problems.append(f"{path}: {error.strerror or error}")
            continue
        ahead = [e for e in entries if e.day > today.isoformat()]
        if ahead:
            problems.append(f"{path}: left out {len(ahead)} entries dated in the future")
        entries = [e for e in entries if e not in ahead]
        if not entries and not ahead:
            problems.append(f"{path}: no dated entries found")
        if entries:
            key = project_key(name, config.aliases)
            logs.setdefault(key, []).extend(entries)
            names.setdefault(key, re.sub(r"[ _-]+notes$", "", name, flags=re.IGNORECASE))

    since = (today - timedelta(days=config.days - 1)).isoformat()
    quiet_before = (today - timedelta(days=config.quiet_after)).isoformat()
    projects = [
        _project(key, repos.get(key, []), logs.get(key, []), called, names.get(key, key), since)
        for key in repos.keys() | logs.keys()
    ]
    projects = [p for p in projects if p["last"]]
    for project in projects:
        project["quiet"] = project["last"] < quiet_before
    projects.sort(key=lambda p: (p["last"], p["latest"], p["id"]), reverse=True)
    return {
        "today": today.isoformat(),
        "days": config.days,
        "quietAfter": config.quiet_after,
        "projects": projects,
        "problems": sorted(problems),
    }


def _project(
    key: str,
    repos: list[Repo],
    entries: list[Entry],
    called: dict[Path, str],
    log_name: str,
    since: str,
) -> dict[str, Any]:
    entries = sorted(entries, key=lambda e: e.day, reverse=True)
    commits = unique_commits([c for repo in repos for c in repo.commits])
    code = [r for r in repos if not re.search(r"[ _-]notes$", r.name, re.IGNORECASE)]
    if code:
        name = called[max(code, key=lambda r: max(c.when for c in r.commits)).path]
    else:
        name = log_name if entries else re.sub(r"[ _-]notes$", "", repos[0].name, flags=re.I)

    days: dict[str, dict[str, Any]] = {}
    for commit in commits:
        if commit.day >= since:
            day = days.setdefault(commit.day, {"commits": [], "log": []})
            day["commits"].append({"time": commit.when[11:16], "subject": commit.subject})
    for entry in entries:
        if entry.day >= since:
            day = days.setdefault(entry.day, {"commits": [], "log": []})
            shown = {
                "title": entry.title,
                "sections": [
                    {"kind": s.kind, "label": s.label, "text": "\n".join(s.lines).strip("\n")}
                    for s in entry.sections
                ],
            }
            if shown not in day["log"]:
                day["log"].append(shown)

    def points(kind: str) -> dict[str, Any] | None:
        found = latest(entries, kind)
        return {"day": found[0], "items": found[1]} if found else None

    seen = [c.day for c in commits] + [e.day for e in entries]
    return {
        "id": key,
        "name": name,
        "first": min(seen, default=""),
        "last": max(seen, default=""),
        "latest": commits[0].when if commits else "",
        "days": days,
        "branches": [
            {
                "repo": repo.name,
                "name": b.name,
                "day": b.day,
                "commits": len(b.new),
                "unpushed": b.unpushed,
                "includes": b.includes,
            }
            for repo in repos
            for b in repo.branches
        ],
        "unpushed": [
            {"repo": r.name, "branch": r.base, "commits": len(r.base_unpushed)}
            for r in repos
            if r.base_unpushed
        ],
        "dirty": [{"folder": folder, "files": n} for r in repos for folder, n in r.dirty],
        "noRemote": [r.name for r in repos if not r.remote],
        "open": points(OPEN),
        "next": points(NEXT),
    }
