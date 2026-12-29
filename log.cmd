@echo off
rem Rebuilds the page from today's state and opens it.
cd /d "%~dp0"
uv run --locked project-log --open || pause
