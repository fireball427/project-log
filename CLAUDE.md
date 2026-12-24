# Project log

- Set up: `uv sync --locked`. Test: `uv run pytest`. Run: `log.cmd`, or `uv run --locked python -X utf8 -m project_log --open`.
- Checks: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`.
- `docs/spec.md` holds the rules that must stay true. Change it together with the code.
- Never write to the folders it reads. New git calls go through `gitrepos.git`.
- `out/` and `config.toml` contain private notes and paths: never commit or paste them.
- Starting git costs about 50 ms on Windows, so read history once per repository and compare in memory.
- To check the page in a browser tool, serve `out/` on 127.0.0.1 with `python -m http.server`. Stop it afterwards.
