"""Joins repositories and dev logs into projects, as plain data for the page."""

import hashlib
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import Config
from .devlogs import NEXT, OPEN, Entry, latest, parse_log, valid_day
from .gitrepos import (
    Branch,
    Commit,
    GitError,
    History,
    Repo,
    common_dir,
    find_places,
    group_branches,
    plain_remote,
    printable,
    read_repo,
)
from .start import start_here

# Folders that only hold notes inside a project, so they never name one.
GENERIC = {"vault", "docs", "doc", "notes"}

# Days without a commit before a finished branch, or an unmerged one, is offered for clean-up.
SETTLED_AFTER = 7
FORGOTTEN_AFTER = 30


def without_notes(name: str) -> str:
    """A "shop notes" folder belongs to the project "shop"."""
    return re.sub(r"[\s_-]+notes$", "", name, flags=re.IGNORECASE)


def project_key(name: str, aliases: dict[str, str]) -> str:
    def plain(text: str) -> str:
        return re.sub(r"[\s_-]+", "-", text.lower()).strip("-")

    known = {plain(old): plain(new) for old, new in aliases.items()}
    key = plain(name)
    key = known.get(key, key)
    key = without_notes(key)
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
    """Names each repository's project, and settles what is unfinished across its clones:
    work merged or pushed in one clone isn't unfinished in another."""
    by_path = {plain_remote(str(repo.path)): repo for repo in repos}

    def home(repo: Repo) -> str:
        """The remote, or the folder of the repository this one was cloned from."""
        at, seen = plain_remote(str(repo.path)), set[str]()
        while at in by_path and by_path[at].remote and at not in seen:
            seen.add(at)
            at = by_path[at].remote
        return at

    groups: dict[str, list[Repo]] = {}
    for repo in repos:
        groups.setdefault(home(repo), []).append(repo)
    called = {}
    for place, clones in groups.items():
        history = History()
        for clone in clones:
            called[clone.path] = clone.name if len(clones) == 1 else place.split("/")[-1]
            history.parents |= clone.history.parents
            history.tree |= clone.history.tree
        # A clone of a single feature branch has no main, so it can't say what is merged.
        sure = [clone for clone in clones if not clone.base_guessed] or clones
        in_main = set().union(*(clone.in_main for clone in sure))
        on_remote = set().union(*(clone.on_remote for clone in clones))

        left = []
        for clone in clones:
            for branch in clone.branches:
                # A single clone has already been compared with its own main.
                proof = history.proof(branch.tip, in_main) if len(clones) > 1 else ""
                if proof:
                    branch.proof = proof
                    clone.finished.append(branch)
                else:
                    left.append(branch)
        leads = {id(b) for b in group_branches(left, history, in_main)}
        for clone in clones:
            clone.covered = [b for b in clone.branches if b.inside]
            clone.branches = sorted(
                (b for b in clone.branches if id(b) in leads),
                key=lambda b: (b.day, b.name),
                reverse=True,
            )
            clone.base_unpushed -= on_remote
            for branch in clone.branches:
                branch.unpushed = len(branch.new - on_remote) if clone.remote else 0
    return called


def item_key(kind: str, place: Path | str, *state: str) -> str:
    """Names a loose end as it is now, so a hidden one shows up again when it changes."""
    text = "\0".join([str(place), *state])
    return f"{kind}|{hashlib.sha256(text.encode()).hexdigest()[:16]}"


def branch_key(repo: Repo, branch: Branch, status: str = "not merged") -> str:
    return item_key("branch", repo.path, branch.name, branch.tip, status)


def label_repos(repos: list[Repo]) -> None:
    names = [repo.name.lower() for repo in repos]
    for repo in repos:
        twice = names.count(repo.name.lower()) > 1
        repo.label = f"{repo.path.parent.name}/{repo.name}" if twice else repo.name
        for branch in repo.branches + repo.finished:
            branch.repo = repo.label


def merge_copies(copies: list[list[Entry]]) -> list[Entry]:
    """One log as it stands in several worktrees. The copy with the newest entry leads, and the
    others add the entries it lacks."""

    def mark(entry: Entry) -> tuple[object, ...]:
        if entry.title:
            return entry.day, entry.title
        # Without a title, only the text tells two entries of a day apart.
        parts = ((s.kind, s.label, "\n".join(s.lines).strip("\n")) for s in entry.sections)
        return entry.day, "", *parts

    merged: list[Entry] = []
    for entries in sorted(copies, key=lambda c: max((e.day for e in c), default=""), reverse=True):
        known = {mark(e) for e in merged}
        merged += [e for e in entries if mark(e) not in known]
    return sorted(merged, key=lambda e: e.day, reverse=True)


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
            found[0].title = found[0].title or printable(file.stem[10:].strip(" -_"))
            entries += found
    return sorted(entries, key=lambda e: e.day, reverse=True)


def _read_repos(
    config: Config, folders: list[Path], say: Callable[[str], None]
) -> tuple[dict[Path, Path | str], dict[Path, Repo | None | str], list[str]]:
    """Each folder's shared .git folder, what was read from each of those, and what couldn't be."""
    problems: list[str] = []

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
    for result in results.values():
        if isinstance(result, Repo):
            problems += [f"{result.path}: {problem}" for problem in result.problems]
    others = sorted(p.name for c, p in first.items() if results[c] is None)
    if others:
        say(f"Left out, no commits by you: {', '.join(others)}")
    return commons, results, problems


def _read_logs(
    config: Config,
    today: date,
    log_paths: list[Path],
    commons: dict[Path, Path | str],
    results: dict[Path, Repo | None | str],
    called: dict[Path, str],
) -> tuple[dict[str, list[Entry]], dict[str, str], list[str]]:
    """Each project's log entries and the name its log gives it, and what couldn't be read."""
    problems: list[str] = []
    logs: dict[str, list[Entry]] = {}
    names: dict[str, str] = {}
    # A log tracked in git appears once per worktree.
    places: dict[tuple[Path, Path], list[Path]] = {}
    for path in log_paths:
        owner = next((p for p in path.parents if p in commons), None)
        common = commons[owner] if owner else ""
        if owner and isinstance(common, Path):
            if results.get(common) is None:
                continue
            spot = common, path.relative_to(owner)
        else:
            spot = path, Path()
        places.setdefault(spot, []).append(path)
    for (place, _), paths in places.items():
        home = results.get(place)
        path = paths[0]
        if isinstance(home, Repo):
            name = called[home.path]
        else:
            name = next((p.name for p in path.parents if p.name.lower() not in GENERIC), path.name)
        try:
            # The last one edited leads when two copies are equally new.
            paths.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            entries = merge_copies([read_log(copy) for copy in paths])
        except OSError as error:
            problems.append(f"{path}: {error.strerror or error}")
            continue
        ahead = [e for e in entries if e.day > today.isoformat()]
        if ahead:
            problems.append(f"{path}: left out {len(ahead)} entries dated in the future")
        entries = [e for e in entries if e.day <= today.isoformat()]
        if not entries and not ahead:
            problems.append(f"{path}: no dated entries found")
        if entries:
            key = project_key(name, config.aliases)
            logs.setdefault(key, []).extend(entries)
            names.setdefault(key, without_notes(name))
    return logs, names, problems


def collect(config: Config, today: date, say: Callable[[str], None] = print) -> dict[str, Any]:
    folders, log_paths, problems = find_places(config.roots, config.depth, config.ignore)
    unnamable = [p for p in folders + log_paths if printable(str(p)) != str(p)]
    problems += [f"{p}: not read, as its name isn't valid UTF-8" for p in unnamable]
    folders = [p for p in folders if p not in unnamable]
    log_paths = [p for p in log_paths if p not in unnamable]

    commons, results, unread = _read_repos(config, folders, say)
    problems += unread
    found = [result for result in results.values() if isinstance(result, Repo)]
    label_repos(found)
    called = join_clones(found)
    repos: dict[str, list[Repo]] = {}
    for repo in found:
        repos.setdefault(project_key(called[repo.path], config.aliases), []).append(repo)
    logs, names, unread = _read_logs(config, today, log_paths, commons, results, called)
    problems += unread
    return _page_data(config, today, repos, logs, names, called, problems)


def _page_data(
    config: Config,
    today: date,
    repos: dict[str, list[Repo]],
    logs: dict[str, list[Entry]],
    names: dict[str, str],
    called: dict[Path, str],
    problems: list[str],
) -> dict[str, Any]:
    since = (today - timedelta(days=config.days - 1)).isoformat()
    quiet_before = (today - timedelta(days=config.quiet_after)).isoformat()
    projects = [
        _project(
            key, repos.get(key, []), logs.get(key, []), called, names.get(key, key), since, today
        )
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
        "start": start_here(projects, today),
        "problems": sorted(map(printable, problems)),
    }


def cleanup(repo: Repo, today: date) -> list[dict[str, Any]]:
    """Branches that could go, and why. Recent ones are left alone: they may still be in use."""
    settled = (today - timedelta(days=SETTLED_AFTER)).isoformat()
    forgotten = (today - timedelta(days=FORGOTTEN_AFTER)).isoformat()
    found = []
    for branch in repo.finished:
        main = repo.base
        why = {
            "commits": f"its work is in {main}",
            "files": f"the same files are in the history of {main}",
            "patches": f"the same changes, apart from spaces, are in the history of {main}, "
            "look before deleting",
            "merges": f"its commits are in {main}, but check its merges before deleting",
        }[branch.proof]
        found.append((branch, why, why))
    for branch in repo.covered:
        why = "it has the same files as" if branch.same_files else "its work is also in"
        why += f" {branch.inside}"
        if branch.inside_repo != repo.label:
            why += f" of {branch.inside_repo}"
        found.append((branch, why, why))
    found = [f for f in found if f[0].touched <= settled]
    # The same key as under "Not merged", because it is the same loose end.
    for branch in repo.branches:
        if branch.touched <= forgotten:
            holds = f" and holds the work of {', '.join(branch.includes)}" * bool(branch.includes)
            found.append((branch, f"not merged{holds}, look before deleting", "not merged"))
    return [
        {
            "key": branch_key(repo, branch, status),
            "repo": repo.label,
            "name": branch.name,
            "day": branch.touched,
            "why": why,
            "folder": branch.folder,
        }
        for branch, why, status in found
    ]


def _project(
    key: str,
    repos: list[Repo],
    entries: list[Entry],
    called: dict[Path, str],
    log_name: str,
    since: str,
    today: date,
) -> dict[str, Any]:
    entries = sorted(entries, key=lambda e: e.day, reverse=True)
    commits = unique_commits([c for repo in repos for c in repo.commits])
    code = [r for r in repos if r.commits and without_notes(r.name) == r.name]
    if code:
        name = called[max(code, key=lambda r: max(c.when for c in r.commits)).path]
    else:
        name = log_name if entries or not repos else without_notes(repos[0].name)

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
        if not found:
            return None
        day, texts = found
        return {"day": day, "items": [{"key": f"{kind}|{key}|{t}", "text": t} for t in texts]}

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
                "key": branch_key(repo, b),
                "repo": repo.label,
                "name": b.name,
                "day": b.day,
                "touched": b.touched,
                "commits": len(b.new),
                "unpushed": b.unpushed,
                "includes": b.includes,
            }
            for repo in repos
            for b in repo.branches
        ],
        "unpushed": [
            {
                "key": item_key("unpushed", r.path, *sorted(r.base_unpushed)),
                "repo": r.label,
                "branch": r.base,
                "commits": len(r.base_unpushed),
            }
            for r in repos
            if r.base_unpushed
        ],
        "dirty": [
            {
                "key": item_key("dirty", folder, *changed),
                "folder": r.label if folder == r.path else folder.name,
                "files": len(changed),
            }
            for r in repos
            for folder, changed in r.dirty
        ],
        "noRemote": [
            {"key": item_key("only here", r.path), "repo": r.label} for r in repos if not r.remote
        ],
        "cleanup": [item for repo in repos for item in cleanup(repo, today)],
        "open": points(OPEN),
        "next": points(NEXT),
    }
