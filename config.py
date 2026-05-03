"""Single-source-of-truth for PermaDepth tunables.

Loads `config.toml` at import time and exposes a nested `cfg` object
with attribute access -- e.g. `cfg.player.hp_max`, `cfg.monsters.rat.ac`.

Edit `config.toml` to rebalance, then restart the game.
"""
from __future__ import annotations

from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:
    import tomli as tomllib  # backport for 3.10


class _Section:
    """Recursive attribute-access wrapper around a dict."""

    def __init__(self, data, path=""):
        self._raw = data
        self._path = path
        for k, v in data.items():
            if isinstance(v, dict):
                setattr(self, k, _Section(v, f"{path}.{k}" if path else k))
            else:
                setattr(self, k, v)

    def __repr__(self):
        return f"<cfg{'.' + self._path if self._path else ''}>"


def _load(path="config.toml"):
    p = Path(path)
    if not p.is_absolute():
        p = Path(__file__).parent / p
    with p.open("rb") as f:
        data = tomllib.load(f)
    return _Section(data)


cfg = _load()
