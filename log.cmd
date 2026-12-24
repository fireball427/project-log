@echo off
rem Rebuilds the page from today's state and opens it.
cd /d "%~dp0"
uv run --locked python -X utf8 -m project_log --open || pause
