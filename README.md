# Project log

One page that shows what happened across all your projects, and what is still unfinished. It reads
git and your dev logs, so there is nothing to fill in.

![The page, with invented projects: a thread of days for each project on the left, and what is still unfinished on the right](assets/screenshot.png)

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

## Run it

You need git and [uv](https://docs.astral.sh/uv/). Once, copy `config.example.toml` to `config.toml`
and set your folders and names. Then double-click `log.cmd`, or run:

```
uv run --locked python -X utf8 -m project_log --open
```

`authors` must list the `user.name` or `user.email` your commits carry, as `git config user.name` and
`git config user.email` show them. A repository without a commit by one of them is left out.

Folders named `node_modules`, `venv`, `__pycache__`, `site-packages`, `templates` or `backups`, and
those starting with a dot, are not searched.

To have a browser refresh rebuild the page, add `--serve` and leave it running (Ctrl+C stops it):

```
uv run --locked python -X utf8 -m project_log --serve --open
```

The address is `http://127.0.0.1:8765/`. Your browser keeps hidden items per address, so those
hidden in the file version show again here.

On Linux, this starts that server at every login and opens the page in a window of its own (your
Chromium-based browser without tabs or address bar; press F5 to refresh):

```
sh autostart.sh
```

It needs systemd. "Project log" in your apps opens the window again. `sh autostart.sh --remove`
undoes it, and `journalctl --user -u project-log` shows why the server didn't start.

For an icon on the desktop (Windows), run this once:

```
powershell -ExecutionPolicy Bypass -File shortcut.ps1
```

The page is written to `out/index.html`. It quotes your notes and is kept out of git: don't share it.

Keys: `/` searches, the up and down arrows move between days, `Esc` goes back.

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
