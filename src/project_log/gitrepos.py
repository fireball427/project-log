"""Finds repositories and dev logs, and reads git state without changing anything."""

import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

SKIP = {"node_modules", "venv", "__pycache__", "site-packages", "templates", "backups"}
LOG_NAME = re.compile(r"(?:^|[^a-z])dev(?:elopment)?[ _-]?log(?:\.md)?$", re.IGNORECASE)
TIMEOUT = 20


class GitError(Exception):
    pass


@dataclass
class Commit:
    hash: str
    when: str  # the author's own local time, ISO 8601
    subject: str

    @property
    def day(self) -> str:
        return self.when[:10]


@dataclass
class Branch:
    name: str
    tip: str
    day: str
    new: set[str]  # commits whose changes are not in the main branch
    unpushed: int = 0
    includes: list[str] = field(default_factory=list)


@dataclass
class Repo:
    name: str
    path: Path
    remote: str = ""  # origin's address, or any other remote's
    commits: list[Commit] = field(default_factory=list)
    base: str = ""
    branches: list[Branch] = field(default_factory=list)
    base_unpushed: set[str] = field(default_factory=set)
    in_main: set[str] = field(default_factory=set)
    on_remote: set[str] = field(default_factory=set)
    dirty: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class Ref:
    commit: str
    day: str
    points_to: str  # for origin/HEAD: the branch it names
    checked_out: bool


class History:
    """Every commit's parents and files, read once so branches are compared in memory."""

    def __init__(self) -> None:
        self.parents: dict[str, list[str]] = {}
        self.tree: dict[str, str] = {}

    def reachable(self, tips: Iterable[str]) -> set[str]:
        seen: set[str] = set()
        todo = list(tips)
        while todo:
            commit = todo.pop()
            if commit not in seen:
                seen.add(commit)
                todo += self.parents.get(commit, [])
        return seen


def git(repo: Path, *args: str) -> str:
    # fsmonitor can name a program to run, so a cloned repository must not get to set it.
    command = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false"]
    command += ["-c", "core.quotepath=false", "-C", str(repo), *args]
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired as error:
        raise GitError(f"git {args[0]} took over {TIMEOUT} seconds") from error
    if done.returncode:
        raise GitError(
            done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "git failed"
        )
    return done.stdout


def lines(repo: Path, *args: str) -> list[str]:
    return git(repo, *args).splitlines()


def find_places(
    roots: Iterable[Path], depth: int, ignore: Iterable[str]
) -> tuple[list[Path], list[Path], list[str]]:
    """Repositories, dev logs (files or folders), and folders that couldn't be opened."""
    skip = SKIP | {name.lower() for name in ignore}
    repos: list[Path] = []
    logs: list[Path] = []
    problems: list[str] = []

    def visit(folder: Path, left: int) -> None:
        try:
            children = sorted(os.scandir(folder), key=lambda e: e.name.lower())
        except OSError as error:
            problems.append(f"{folder}: {error.strerror or error}")
            return
        for child in children:
            if child.name == ".git":
                repos.append(folder)
            if child.name.startswith(".") or child.name.lower() in skip:
                continue
            if child.is_symlink() or child.is_junction():
                continue
            is_folder = child.is_dir()
            if LOG_NAME.search(child.name) and (is_folder or child.name.lower().endswith(".md")):
                logs.append(Path(child.path))
            elif is_folder and left > 0:
                visit(Path(child.path), left - 1)

    for root in roots:
        visit(root, depth)
    return list(dict.fromkeys(repos)), list(dict.fromkeys(logs)), problems


def common_dir(path: Path) -> Path:
    """The shared .git folder: the same for a repository and all its worktrees."""
    found = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(found).resolve()


def read_repo(
    path: Path, common: Path, authors: set[str], ignore_branches: Iterable[str] = ()
) -> Repo | None:
    """None when none of the commits are by `authors`."""
    home = common.parent if common.name == ".git" else path
    repo = Repo(home.name, home)
    refs = _refs(path)
    # A detached HEAD can hold commits that no branch has.
    detached = "" if any(ref.checked_out for ref in refs.values()) else _head(path)
    if not refs and not detached:
        return None
    history = History()
    form = "--format=%H%x1f%P%x1f%T%x1f%aI%x1f%an%x1f%ae%x1f%s"
    sources = ["--branches", "--remotes", *([detached] if detached else [])]
    for line in lines(path, "log", *sources, form):
        hash_, parents, tree, when, name, email, subject = line.split("\x1f", 6)
        history.parents[hash_] = parents.split()
        history.tree[hash_] = tree
        if name.lower() in authors or email.lower() in authors:
            repo.commits.append(Commit(hash_, when, subject))
    if not repo.commits:
        return None

    repo.remote = _remote(path)
    repo.on_remote = history.reachable(
        ref.commit for name, ref in refs.items() if name.startswith("refs/remotes/")
    )
    repo.base, copies = _bases(refs)
    if copies:
        repo.in_main = history.reachable(refs[copy].commit for copy in copies)
        wanted = {
            name: ref
            for name, ref in refs.items()
            if not any(fnmatch(name.removeprefix("refs/heads/"), p) for p in ignore_branches)
        }
        repo.branches = _unmerged(path, wanted, history, repo, copies)
        local = refs.get(f"refs/heads/{repo.base}")
        if repo.remote and local:
            repo.base_unpushed = history.reachable([local.commit]) - repo.on_remote
    for folder in _worktrees(path):
        changed = len(lines(folder, "status", "--porcelain"))
        if changed:
            repo.dirty.append((folder.name, changed))
    return repo


def _head(path: Path) -> str:
    try:
        return git(path, "rev-parse", "-q", "--verify", "HEAD").strip()
    except GitError:
        return ""


def _remote(path: Path) -> str:
    try:
        rows = lines(path, "config", "--get-regexp", r"^remote\..*\.url$")
    except GitError:  # git's way of saying there is none
        return ""
    urls = dict(row.split(" ", 1) for row in rows if " " in row)
    url = urls.get("remote.origin.url") or next(iter(urls.values()), "")
    return plain_remote(url)


def plain_remote(url: str) -> str:
    """One spelling for the https, ssh and folder forms of an address, without any login."""
    url = re.sub(r"^\w+://", "", url.replace("\\", "/"))
    url = re.sub(r"^[^/@]*@", "", url)
    url = re.sub(r"^([^/:]{2,}):(?:\d+/)?", r"\1/", url)
    return url.rstrip("/").removesuffix(".git").lower()


def _refs(path: Path) -> dict[str, Ref]:
    form = "--format=%(refname)%1f%(objectname)%1f%(authordate:short)%1f%(symref)%1f%(HEAD)"
    found = {}
    for line in lines(path, "for-each-ref", form, "refs/heads", "refs/remotes"):
        name, commit, day, points_to, head = line.split("\x1f")
        found[name] = Ref(commit, day, points_to, head == "*")
    return found


def _bases(refs: dict[str, Ref]) -> tuple[str, list[str]]:
    """The main branch's name, and its local and fetched copies."""
    names = ["main", "master"]
    if remote_head := refs.get("refs/remotes/origin/HEAD"):
        names.insert(0, remote_head.points_to.removeprefix("refs/remotes/origin/"))
    names += [n.removeprefix("refs/heads/") for n, ref in refs.items() if ref.checked_out]
    for name in names:
        copies = [r for r in (f"refs/heads/{name}", f"refs/remotes/origin/{name}") if r in refs]
        if copies:
            return name, copies
    return "", []


def _unmerged(
    path: Path, refs: dict[str, Ref], history: History, repo: Repo, copies: list[str]
) -> list[Branch]:
    main_trees = {history.tree[commit] for commit in repo.in_main if commit in history.tree}
    left: list[Branch] = []
    reach: dict[str, set[str]] = {}
    for ref, at in refs.items():
        name = ref.removeprefix("refs/heads/")
        if name == ref or name == repo.base or at.commit in repo.in_main:
            continue
        if history.tree[at.commit] in main_trees:
            continue
        # "+" marks a commit whose patch is not in that copy of main yet.
        missing = [
            {row[2:] for row in lines(path, "cherry", copy, ref) if row.startswith("+")}
            for copy in copies
        ]
        new = set.intersection(*missing)
        if new:
            unpushed = len(new - repo.on_remote) if repo.remote else 0
            left.append(Branch(name, at.commit, at.day, new, unpushed))
            reach[name] = history.reachable([at.commit]) - repo.in_main

    # Going from newest to oldest, a branch is listed under the first one that holds its work:
    # all its commits, or exactly the same files.
    left.sort(key=lambda b: (b.day, len(reach[b.name]), b.name), reverse=True)
    leads: list[Branch] = []
    for branch in left:
        for lead in leads:
            same_files = history.tree[lead.tip] == history.tree[branch.tip]
            if same_files or branch.tip in reach[lead.name]:
                lead.includes.append(branch.name)
                break
        else:
            leads.append(branch)
    return leads


def _worktrees(path: Path) -> list[Path]:
    rows = lines(path, "worktree", "list", "--porcelain")
    trees = []
    for block in "\n".join(rows).split("\n\n"):
        fields = block.splitlines()
        if fields and "bare" not in fields:
            tree = Path(fields[0].removeprefix("worktree "))
            if tree.is_dir():
                trees.append(tree)
    return trees
