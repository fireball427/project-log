# Project log

**See what you did, and what you left unfinished, across all your git repositories on one page.**

If you work on many side projects, it is easy to lose track: a branch you never merged, commits you
never pushed, a repository that exists only on your laptop, a next step you wrote down and forgot.
`git status` tells you about one repository at a time. Project log scans a whole folder of them and
shows:

- **where you left off** in each project, and what to pick up first;
- **unmerged branches, unpushed commits and uncommitted files** in every repository;
- **a timeline of your work** by day, from your commits and your dev logs.

There is nothing to fill in: it reads git and the `DEVLOG.md` files you already keep, if you keep any.
It runs on your own computer, has no account or tracking, and never changes your repositories.

![Opening a day, hiding a suggestion, searching, and showing one project, all with invented projects](assets/demo.gif)

```
git clone https://github.com/fireball427/project-log.git
cd project-log
uv run project-log --open
```

You need git and [uv](https://docs.astral.sh/uv/) 0.9.17 or newer, on Linux or Windows. If you use
partial clones, use git 2.45 or newer, so that reading them never downloads anything. The first run asks which
folder holds your projects and finds your commits by the name and email in git's settings.

## What it shows

- Each project is a thread, newest work at the top. A thread that stops low on the page has gone cold.
- Each star is a day of work: bigger with more commits, flared if a dev log was written, with a
  hollow ring if a branch from that day isn't merged. Choose one to read the log and the commits.
- **Loose ends** lists branches not merged, commits not pushed, files not committed, and the latest
  "open" and "next" from each dev log.
- **Start here** picks up to three things: what could be lost, what is nearly done, and where you left
  off. [docs/spec.md](docs/spec.md) says how.
- **Could be cleaned up** names branches that probably aren't needed any more, and why. The page never
  deletes anything.
- **Hide** puts a loose end away until it changes. Your browser remembers this for the page's address,
  so another browser starts fresh.

It only reads your folders. It doesn't use the network, so "pushed" and "merged" are as of your last
`git fetch`.

## Ways to run it

| You want | Do this |
|---|---|
| Build the page and open it | `uv run project-log --open`, or double-click `log.cmd` on Windows |
| Rebuild it on every browser refresh | `uv run project-log --serve --open`, and leave it running (Ctrl+C stops it) |
| Have it open at every login (Linux with systemd and `python3`) | `sh autostart.sh` |
| An icon on the desktop (Windows) | `powershell -ExecutionPolicy Bypass -File shortcut.ps1` |

`autostart.sh` starts the server at login and opens the page in a window of its own, in a
Chromium-based browser if you have one. "Project log" in your apps opens the window again.
`sh autostart.sh --remove` undoes it, and `journalctl --user -u project-log` shows why the server
didn't start.

The page is written to `out/index.html`. It quotes your notes and is kept out of git: don't share it.
With `--serve` it is at `http://127.0.0.1:8765/`, which only your own computer can open. Your browser
keeps hidden items per address, so those hidden in the file show again there.

Keys: `/` searches, the up and down arrows move between days, `Esc` goes back.

## Settings

They are in `config.toml`, which the first run writes. Each one is explained there and in
[config.example.toml](config.example.toml).

- `authors` must list the `user.name` or `user.email` your commits carry. A repository without a
  commit by one of them is left out, so add any older names or emails you have used.
- Folders named `node_modules`, `venv`, `__pycache__`, `site-packages`, `templates` or `backups`, and
  those starting with a dot, are not searched.

## Dev logs it understands

- A file such as `DEVLOG.md` or `Dev log.md` with a date in each entry's heading (`## 2026-12-25 - Title`),
  or a list whose points start with a date.
- A folder such as `Dev log/` with one file per day (`2026-12-25.md`).

Inside an entry, sections named "Open" and "Next" feed the loose ends. A folder called `app-notes`
belongs to the project `app`; other names can be joined under `[aliases]`.

## Development

```
uv sync --locked
uvx pre-commit install
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

The tests of the page's own script need [Node](https://nodejs.org/) and are skipped without it.

The rules it follows are in [docs/spec.md](docs/spec.md).

## License

[MIT](LICENSE)
