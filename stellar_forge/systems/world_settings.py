"""Per-world rules chosen when a world is created (and editable later).

Stored on ``GameState.world`` as ``{option_id: choice_id}`` so saves stay
plain JSON. Gameplay code asks for a number with :func:`value`.
"""
from __future__ import annotations

import zlib

# option id -> (label, [(choice id, choice label, value)], description, editable after creation)
OPTIONS: dict[str, tuple[str, list[tuple[str, str, float]], str, bool]] = {
    "enemies": ("Enemy density",
                [("low", "Low", 0.5), ("normal", "Normal", 1.0), ("high", "High", 1.6)],
                "How often raiders appear in space and creatures roam planets and caves.", True),
    "fuel": ("Fuel use",
             [("low", "Low", 0.5), ("normal", "Normal", 1.0), ("high", "High", 1.5)],
             "How fast your engines burn fuel.", True),
    "rewards": ("Credit income",
                [("low", "Low", 0.75), ("normal", "Normal", 1.0), ("high", "High", 1.5)],
                "Multiplies every credit you earn.", True),
    "start_credits": ("Starting credits",
                      [("low", "50", 50), ("normal", "150", 150), ("high", "1000", 1000)],
                      "Credits in your wallet on day one.", False),
    "max_players": ("Co-op players",
                    [("2", "2", 2), ("3", "3", 3), ("4", "4", 4)],
                    "Most players (you included) who can be in this world at once.", True),
}
DEFAULTS = {"enemies": "normal", "fuel": "normal", "rewards": "normal", "start_credits": "normal",
            "max_players": "4"}
NAME_MAX = 20


def defaults() -> dict:
    return dict(DEFAULTS)


def _choices(opt: str):
    return OPTIONS[opt][1]


def choice(world: dict | None, opt: str) -> str:
    cid = (world or {}).get(opt, DEFAULTS[opt])
    return cid if any(c[0] == cid for c in _choices(opt)) else DEFAULTS[opt]


def value(world: dict | None, opt: str) -> float:
    cid = choice(world, opt)
    return next(v for c, _l, v in _choices(opt) if c == cid)


def label(world: dict | None, opt: str) -> str:
    cid = choice(world, opt)
    return next(lbl for c, lbl, _v in _choices(opt) if c == cid)


def cycle(world: dict, opt: str, d: int = 1) -> None:
    ids = [c for c, _l, _v in _choices(opt)]
    i = ids.index(choice(world, opt))
    world[opt] = ids[(i + d) % len(ids)]


def keep_creature(world: dict | None, uid: str) -> bool:
    """Low density: deterministically drop about half of the planet's creatures."""
    m = value(world, "enemies")
    if m >= 1.0:
        return True
    return (zlib.crc32(uid.encode()) % 1000) / 1000.0 < m


def extra_creature(world: dict | None, uid: str) -> bool:
    """High density: deterministically add a companion to some creatures."""
    m = value(world, "enemies")
    if m <= 1.0:
        return False
    return (zlib.crc32((uid + "+").encode()) % 1000) / 1000.0 < (m - 1.0)


def clean_name(raw: str) -> str:
    return " ".join(raw.split())[:NAME_MAX]
