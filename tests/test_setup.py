"""The first run writes settings that load."""

import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from project_log import __main__ as main_module
from project_log.config import ConfigError, load
from project_log.setup import write_config

EXAMPLE = Path(__file__).parents[1] / "config.example.toml"


def answers(*given: str) -> Callable[[str], str]:
    left = iter(given)
    return lambda _: next(left)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty home folder, so the real git settings and folders are not used."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return home


def test_names_come_from_git_and_enter_takes_the_usual_folder(home: Path) -> None:
    (home / "dev").mkdir()
    settings = '[user]\n\tname = Zoë \\"Zo\\" 😀\n\temail = zoe@example.com\n'
    (home / ".gitconfig").write_text(settings, encoding="utf-8")
    write_config(home / "config.toml", EXAMPLE, answers(""))
    config = load(home / "config.toml")
    assert config.roots == [home / "dev"]
    assert config.authors == {'zoë "zo" 😀', "zoe@example.com"}
    assert config.ignore_branches == ["backup/*"]


def test_it_asks_again_until_the_answers_can_be_used(home: Path) -> None:
    folder = home / "my work"
    folder.mkdir()
    given = answers("", "~nobody-by-this-name", str(home / "missing"), f'"{folder}"', " ", "Me")
    write_config(home / "config.toml", EXAMPLE, given)
    config = load(home / "config.toml")
    assert (config.roots, config.authors) == ([folder], {"me"})


@pytest.mark.skipif(sys.platform == "win32", reason="Windows guesses a path for any ~name")
def test_an_unknown_home_folder_in_the_settings_is_named(home: Path) -> None:
    config = home / "config.toml"
    config.write_text('roots = ["~nobody-by-this-name"]\nauthors = ["me"]\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="home folder"):
        load(config)


def test_stopping_halfway_writes_nothing(home: Path) -> None:
    def stop(_: str) -> str:
        raise KeyboardInterrupt

    with pytest.raises(ConfigError, match="Nothing was written"):
        write_config(home / "config.toml", EXAMPLE, stop)
    assert not (home / "config.toml").exists()


@pytest.mark.parametrize("terminal", [True, False])
def test_only_a_terminal_is_asked(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], terminal: bool
) -> None:
    (home / "dev").mkdir()
    config, out = home / "config.toml", home / "index.html"
    monkeypatch.setattr(main_module, "DEFAULT_CONFIG", config)
    monkeypatch.setattr("sys.argv", ["project-log", "--out", str(out)])
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal, raising=False)
    monkeypatch.setattr("builtins.input", answers("", "Me"))
    assert main_module.main() == (0 if terminal else 1)
    assert config.exists() == out.exists() == terminal
    if not terminal:
        assert "No settings at" in capsys.readouterr().err
