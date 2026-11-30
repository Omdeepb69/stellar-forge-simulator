"""Rewrite keyboard instructions for touch screens.

Story lines, hints, toasts and objectives were written for a keyboard
("press [E] to board", "TAB-select a target"). On a phone the same text should
say what to tap instead. ``touchify`` does that; text without key references
comes back untouched.
"""
from __future__ import annotations

import re

# what to tap for each key; names starting with "tap " are complete instructions
BUTTONS = {
    "E": "the action button", "L": "the action button", "M": "tap the radar", "B": "tap the objective",
    "P": "tap the target twice", "C": "the Pause menu", "H": "tap your vitals", "S": "BRAKE", "W": "JUMP",
    "V": "pinch", "Q": "SWAP", "O": "tap your rocket", "TAB": "tap a planet", "SPACE": "FIRE", "F": "GUN",
    "ESC": "pause", "ESCAPE": "pause",
}
WHOLE = {
    "Arrow keys or A/D to walk, W or Up to jump, hold it to use the jetpack. [E] boards the rocket.":
        "Walk with the left stick. JUMP jumps - hold it in the air for the jetpack. "
        "The action button boards the rocket.",
    "Up/Down to browse": "swipe to browse",
    "Left/Right choose  ·  Enter select  ·  Esc back": "tap a world",
    "Esc back  ·  hold Down to speed up": "tap to go back",
    "[E] read glyphs": "USE: read glyphs",
}
_KEYISH = ("[", "TAB", "Enter", "click", "Esc", "Up/Down", "Left/Right")
# whole phrases first, so the common sentences read naturally
PHRASES = [
    (r"TAB-select a (?:body|target)", "tap a planet"),
    (r"TAB-select", "tap"),
    (r"click the galaxy map \[M\] for a waypoint", "tap the radar for the galaxy map and a waypoint"),
    (r"on the map \[M\]", "on the galaxy map (tap the radar)"),
    (r"click the galaxy map", "tap the galaxy map"),
    (r"press \[P\] for autopilot", "tap the target again for autopilot"),
    (r"\s*\(\[P\] autopilot\)", "  - Fly there from the galaxy map"),
    (r"[Pp]ress \[C\] any time in space to hail them", "Hail them any time in space from the Pause menu"),
    (r"press \[C\] in space to hail them", "hail them from the Pause menu in space"),
    (r"\[B\] opens the Logbook", "Tap the objective to open the Logbook"),
    (r"\[Q\] switches", "SWAP switches"),
    (r"\b([Pp])ress Enter\b", lambda m: "Tap" if m.group(1) == "P" else "tap"),
]
_PRESS = re.compile(r"\b([Pp])ress \[([A-Z ]+)\]")
_BRACKET = re.compile(r"\[([A-Z ]{1,10})\]")


def _name(key: str) -> str:
    return BUTTONS.get(key.strip().upper(), key.strip())


def _press(m) -> str:
    name = _name(m.group(2))
    cap = m.group(1) == "P"
    if name.startswith("tap "):
        return ("T" if cap else "t") + name[1:]
    return ("Tap " if cap else "tap ") + name


def on_screen(msg: str) -> str:
    """For text drawn straight to the screen: rewritten only while touch controls are active."""
    if msg and any(s in msg for s in _KEYISH):
        from .hud import TOUCH_UI
        if TOUCH_UI:
            return touchify(msg)
    return msg


def touchify(msg: str) -> str:
    if not msg or not any(s in msg for s in _KEYISH):
        return msg
    if msg in WHOLE:
        return WHOLE[msg]
    out = msg
    for pat, rep in PHRASES:
        out = re.sub(pat, rep, out)
    out = _PRESS.sub(_press, out)
    out = re.sub(r"\bwith \[([A-Z ]+)\]", lambda m: "with " + _name(m.group(1)), out)
    out = _BRACKET.sub(lambda m: "(" + re.sub(r"^the ", "", _name(m.group(1))) + ")", out)
    return out
