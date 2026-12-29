"""Settings, read from config.toml."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass
class Config:
    roots: list[Path]
    authors: set[str]
    depth: int = 4
    days: int = 90
    quiet_after: int = 14
    ignore: list[str] = field(default_factory=list)
    ignore_branches: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)


def load(path: Path) -> Config:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ConfigError(f"No settings at {path}. Copy config.example.toml there.") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} isn't valid TOML: {error}") from None
    unknown = raw.keys() - Config.__dataclass_fields__.keys()
    if unknown:
        raise ConfigError(f"Unknown setting in {path}: {', '.join(sorted(unknown))}")
    for name, kind in {
        "roots": list,
        "authors": list,
        "ignore": list,
        "ignore_branches": list,
        "aliases": dict,
    }.items():
        if name in raw and not isinstance(raw[name], kind):
            raise ConfigError(f"{name} has the wrong type in {path}")
    for name in ("depth", "days", "quiet_after"):
        if name in raw and (type(raw[name]) is not int or raw[name] < 1):
            raise ConfigError(f"{name} must be a whole number above 0 in {path}")
    if not raw.get("roots") or not raw.get("authors"):
        raise ConfigError(f"{path} needs both roots and authors")
    try:
        raw["roots"] = [Path(root).expanduser() for root in raw["roots"]]
    except RuntimeError:  # ~name, when there is no such user
        raise ConfigError(f"roots in {path} names a home folder that doesn't exist") from None
    raw["authors"] = {str(author).lower() for author in raw["authors"]}
    return Config(**raw)
