"""Narration loader.

Each text key in ``texts.toml`` looks like::

    [scenes.wake_up]
    default    = "..."
    llm_prompt = \"\"\"...\"\"\"

`default` is what we display today. `llm_prompt` is the instruction that
will eventually be sent to an LLM (local or remote) to *generate* a
batch of variants. Generation happens offline; the batch is written to
``variants.toml`` as::

    "scenes.wake_up" = ["variant a", "variant b", ...]

At runtime ``get(key)`` picks a random variant if any are loaded, else
falls back to ``default``. No live LLM call is wired up yet -- this
module just gives us the seam to plug it into later.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

try:
    # Python 3.11+ -- tomllib is in the stdlib.
    import tomllib  # type: ignore[import-not-found]
except ModuleNotFoundError:
    # Python 3.10 and earlier -- tomli is the same code packaged for
    # older Pythons. Listed in requirements.txt with an environment
    # marker so it's only installed where it's actually needed.
    import tomli as tomllib  # type: ignore[no-redef]


_DATA: dict = {}
_VARIANTS: dict = {}


def load(path="texts.toml") -> None:
    """Load text definitions from a TOML file."""
    global _DATA
    p = Path(path)
    if not p.is_absolute():
        p = Path(__file__).parent / p
    with p.open("rb") as f:
        _DATA = tomllib.load(f)


def load_variants(path="variants.toml") -> None:
    """Load preloaded LLM variants if the file exists; otherwise no-op.

    Expected format: a flat TOML mapping of dotted keys to a list of
    strings, e.g. ``"scenes.wake_up" = ["...", "..."]``.
    """
    global _VARIANTS
    p = Path(path)
    if not p.is_absolute():
        p = Path(__file__).parent / p
    if not p.exists():
        _VARIANTS = {}
        return
    with p.open("rb") as f:
        _VARIANTS = tomllib.load(f)


def get(key, *, rng=None) -> str:
    """Return narration text for `key`.

    Prefers a preloaded LLM variant; falls back to the default; finally
    returns a debug placeholder so missing keys are visible in-game.
    """
    chooser = rng if rng is not None else random
    variants = _VARIANTS.get(key)
    if variants:
        return chooser.choice(variants)
    entry = _resolve(key)
    if entry is None:
        return f"[missing text: {key}]"
    return entry.get("default", f"[no default for {key}]")


def get_prompt(key):
    """Return the LLM prompt template for `key`, if any."""
    entry = _resolve(key)
    if entry is None:
        return None
    return entry.get("llm_prompt")


def all_keys():
    """Every dotted key that has a `default` entry."""
    keys = []

    def walk(prefix, node):
        for k, v in node.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                if "default" in v:
                    keys.append(full)
                else:
                    walk(full, v)

    walk("", _DATA)
    return keys


def _resolve(key):
    node = _DATA
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) else None
