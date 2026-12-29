"""Finds repositories and dev logs, and reads git state without changing anything."""

import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from fnmatch import fnmatch
from pathlib import Path

SKIP = {"node_modules", "venv", "__pycache__", "site-packages", "templates", "backups"}
LOG_NAME = re.compile(r"(?:^|[^a-z])dev(?:elopment)?[ _-]?log(?:\.md)?$", re.IGNORECASE)
TIMEOUT = 20


def printable(text: str) -> str:
    """A file name's bytes needn't be UTF-8, and the page can only hold text that is."""
    return text.encode("utf-8", "backslashreplace").decode()


class GitError(Exception):
    def __init__(self, message: str, code: int = -1) -> None:
        super().__init__(message)
        self.code = code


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
    inside: str = ""  # the branch it is listed under
    inside_repo: str = ""
    folder: str = ""  # the worktree it is checked out in
    touched: str = ""  # the day its last commit was made here, also after a rebase or amend
    repo: str = ""
    # How a finished branch's work was found in main: "commits", "files", "patches", or "merges"
    # when it has merge commits, whose own changes git doesn't compare.
    proof: str = ""
    same_files: bool = False  # as the branch it is listed under


@dataclass
class Ref:
    commit: str
    day: str
    points_to: str  # for origin/HEAD: the branch it names
    checked_out: bool
    folder: str
    touched: str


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

    def proof(self, tip: str, in_main: set[str]) -> str:
        """How main holds this tip, judging by commits and files: "" if neither shows it."""
        if tip in in_main:
            return "commits"
        return "files" if self.files_in_main(tip, in_main) else ""

    def files_in_main(self, tip: str, in_main: set[str]) -> bool:
        """Whether main reached exactly these files by another route, such as a squash. Main's
        commits below the branch don't count: a revert has the files of one of those."""
        later = in_main - self.reachable([tip])
        return any(self.tree.get(commit) == self.tree[tip] for commit in later)


@dataclass
class Repo:
    name: str
    path: Path
    remote: str = ""  # origin's address, or any other remote's
    history: History = field(default_factory=History)
    commits: list[Commit] = field(default_factory=list)
    base: str = ""
    base_guessed: bool = False  # no main or master, so another branch stands in for it
    branches: list[Branch] = field(default_factory=list)
    finished: list[Branch] = field(default_factory=list)  # their work is in the main branch
    covered: list[Branch] = field(default_factory=list)  # their work is in another branch
    label: str = ""  # the name, with its parent folder when two are called the same
    base_unpushed: set[str] = field(default_factory=set)
    in_main: set[str] = field(default_factory=set)
    on_remote: set[str] = field(default_factory=set)
    dirty: list[tuple[Path, list[str]]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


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
            # A partial clone would otherwise download what it lacks.
            env=os.environ | {"GIT_NO_LAZY_FETCH": "1"},
        )
    except subprocess.TimeoutExpired as error:
        raise GitError(f"git {args[0]} took over {TIMEOUT} seconds") from error
    if done.returncode:
        said = done.stderr.strip().splitlines() or ["git failed"]
        raise GitError(said[-1], done.returncode)
    return done.stdout


def lines(repo: Path, *args: str) -> list[str]:
    # Not splitlines(), which also splits at characters a commit subject may contain.
    return [line for line in git(repo, *args).split("\n") if line]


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
            is_repo = is_folder and os.path.lexists(os.path.join(child.path, ".git"))
            is_log = is_folder or child.name.lower().endswith(".md")
            if LOG_NAME.search(child.name) and is_log and not is_repo:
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
    """None when there are commits, but none by `authors`. Branches are not grouped yet."""
    if common.name == ".git" and common.parent.is_dir():
        path = common.parent  # the main worktree, whichever one was found first
    repo = Repo(path.name, path)
    refs = _refs(path)
    worktrees, detached, unreadable = _worktrees(path)
    repo.problems += unreadable
    history = repo.history
    if refs or detached:
        form = "--format=%H%x1f%P%x1f%T%x1f%aI%x1f%an%x1f%ae%x1f%s"
        found = git(
            path, "log", "-z", "--no-show-signature", form, "--branches", "--remotes", *detached
        )
        for row in found.split("\0"):
            if not row:
                continue
            hash_, parents, tree, when, name, email, subject = row.split("\x1f", 6)
            history.parents[hash_] = parents.split()
            history.tree[hash_] = tree
            if name.lower() in authors or email.lower() in authors:
                try:
                    datetime.fromisoformat(when)
                except ValueError:
                    raise ValueError(f"commit {hash_[:8]} has no readable date") from None
                repo.commits.append(Commit(hash_, when, subject))
        if not repo.commits:
            return None

    remotes, repo.remote, has_filters = _settings(path)
    repo.on_remote = history.reachable(
        ref.commit for name, ref in refs.items() if name.startswith("refs/remotes/")
    )
    repo.base, repo.base_guessed, copies = _bases(refs, remotes)
    if copies:
        repo.in_main = history.reachable(refs[copy].commit for copy in copies)
        wanted = {
            name: ref
            for name, ref in refs.items()
            if not any(fnmatch(name.removeprefix("refs/heads/"), p) for p in ignore_branches)
        }
        repo.branches, repo.finished = _sort_branches(path, wanted, repo, copies)
        local = refs.get(f"refs/heads/{repo.base}")
        if repo.remote and local:
            repo.base_unpushed = history.reachable([local.commit]) - repo.on_remote
    elif refs:
        repo.problems.append("no main branch found, so its branches weren't checked")
    for folder in worktrees:
        # git status would run them. A worktree can have filters that the others don't.
        if has_filters if folder == path else _settings(folder)[2]:
            where = "" if folder == path else f"the worktree {folder.name} "
            what = "has its own filter programs, so its uncommitted files weren't checked"
            repo.problems.append(where + what)
            continue
        # Looking inside a submodule would run the filters in its own settings.
        changed = lines(folder, "status", "--porcelain", "--ignore-submodules=dirty")
        if changed:
            repo.dirty.append((folder, changed))
    return repo


def _settings(path: Path) -> tuple[list[str], str, bool]:
    """The remotes' names, the main remote's address, and whether the repository's own settings,
    as they apply in this folder, name filter programs. The user's global ones don't count."""
    wanted = r"^(remote\..*\.url|filter\..*\.(clean|process))$"
    try:
        found = git(path, "config", "--show-scope", "--includes", "-z", "--get-regexp", wanted)
    except GitError as error:
        if error.code == 1:  # git's way of saying there are none
            return [], "", False
        raise
    urls: dict[str, str] = {}
    has_filters = False
    parts = found.split("\0")
    for scope, row in zip(parts[0::2], parts[1::2], strict=False):
        if scope not in {"local", "worktree"}:
            continue
        key, _, value = row.partition("\n")
        if not key.startswith("remote."):
            has_filters = True
        elif scope == "local":
            urls[key.removeprefix("remote.").removesuffix(".url")] = value
    names = sorted(urls, key=lambda name: name != "origin")
    return names, plain_remote(urls[names[0]]) if names else "", has_filters


def plain_remote(url: str) -> str:
    """One spelling for the https, ssh and folder forms of an address, without any login."""
    url = re.sub(r"^\w+://", "", url.replace("\\", "/"))
    url = re.sub(r"^[^/@]*@", "", url)
    url = re.sub(r"^([^/:]{2,}):(?:\d+/)?", r"\1/", url)
    return url.rstrip("/").removesuffix(".git").lower()


def _refs(path: Path) -> dict[str, Ref]:
    form = "--format=%(refname)%1f%(objectname)%1f%(authordate:short)%1f%(symref)%1f%(HEAD)"
    form += "%1f%(worktreepath)%1f%(committerdate:short)"
    found = {}
    for line in lines(path, "for-each-ref", form, "refs/heads", "refs/remotes"):
        name, commit, day, points_to, head, folder, touched = line.split("\x1f")
        found[name] = Ref(commit, day, points_to, head == "*", Path(folder).name, touched)
    return found


def _bases(refs: dict[str, Ref], remotes: list[str]) -> tuple[str, bool, list[str]]:
    """The main branch's name, whether it is a guess, and its local and fetched copies."""
    names = []
    for remote in remotes:
        if head := refs.get(f"refs/remotes/{remote}/HEAD"):
            names.append(head.points_to.removeprefix(f"refs/remotes/{remote}/"))
    names += ["main", "master"]
    known = len(names)
    local = [name for name in refs if name.startswith("refs/heads/")]
    names += [
        n.removeprefix("refs/heads/") for n in local if refs[n].checked_out or len(local) == 1
    ]
    for at, name in enumerate(names):
        places = [f"refs/heads/{name}", *(f"refs/remotes/{remote}/{name}" for remote in remotes)]
        copies = [place for place in places if place in refs]
        if copies:
            return name, at >= known, copies
    return "", False, []


def _sort_branches(
    path: Path, refs: dict[str, Ref], repo: Repo, copies: list[str]
) -> tuple[list[Branch], list[Branch]]:
    """The branches with work that isn't in main yet, and those without."""
    left: list[Branch] = []
    finished: list[Branch] = []
    for ref, at in refs.items():
        name = ref.removeprefix("refs/heads/")
        if name == ref or name == repo.base:
            continue
        branch = Branch(name, at.commit, at.day, set(), folder=at.folder, touched=at.touched)
        branch.proof = repo.history.proof(at.commit, repo.in_main)
        if branch.proof:
            finished.append(branch)
            continue
        # "+" marks a commit whose patch is not in that copy of main yet.
        missing = [
            {row[2:] for row in lines(path, "cherry", copy, ref) if row.startswith("+")}
            for copy in copies
        ]
        branch.new = set.intersection(*missing)
        own = repo.history.reachable([at.commit]) - repo.in_main
        merges = any(len(repo.history.parents.get(commit, [])) > 1 for commit in own)
        branch.proof = "merges" if merges else "patches"
        (left if branch.new else finished).append(branch)
    return left, finished


def group_branches(branches: list[Branch], history: History, in_main: set[str]) -> list[Branch]:
    """Lists a branch under one that holds its work: all its commits, or exactly its files."""
    reach = {b.tip: history.reachable([b.tip]) - in_main for b in branches}
    # A branch always reaches more commits than one it contains, so the largest go first.
    leads: list[Branch] = []
    for branch in sorted(branches, key=lambda b: (len(reach[b.tip]), b.day, b.name), reverse=True):
        for lead in leads:
            same_files = history.tree[lead.tip] == history.tree[branch.tip]
            if same_files or branch.tip in reach[lead.tip]:
                branch.inside, branch.inside_repo = lead.name, lead.repo
                branch.same_files = branch.tip not in reach[lead.tip]
                if branch.name != lead.name and branch.name not in lead.includes:
                    lead.includes.append(branch.name)
                break
        else:
            leads.append(branch)
    return sorted(leads, key=lambda b: (b.day, b.name), reverse=True)


def _worktrees(path: Path) -> tuple[list[Path], list[str], list[str]]:
    """The folders, the commits of those that aren't on a branch, and what couldn't be read."""
    folders, detached, unreadable = [], [], []
    for block in git(path, "worktree", "list", "--porcelain").split("\n\n"):
        fields = block.strip().splitlines()
        if not fields or "bare" in fields:
            continue
        folder = Path(fields[0].removeprefix("worktree "))
        if folder.is_dir():
            folders.append(folder)
        elif "\ufffd" in str(folder):  # git's output was read as UTF-8
            unreadable.append(f"the worktree {folder.name} wasn't checked: not a valid UTF-8 name")
        if "detached" in fields:
            detached += [f.removeprefix("HEAD ") for f in fields if f.startswith("HEAD ")]
    return folders, detached, unreadable
