"""Rewrite keyboard instructions for touch screens.

Story lines, hints, toasts and objectives were written for a keyboard
("press [E] to board", "TAB-select a target"). On a phone the same text should
name the on-screen buttons instead. ``touchify`` does that; it leaves text
without key references untouched.
"""
from __future__ import annotations

import re

# key in brackets -> the on-screen button that does it
BUTTONS = {
    "E": "the action button", "L": "the action button", "M": "MAP", "B": "LOG", "P": "AUTO", "C": "CORPS",
    "H": "HEAL", "S": "BRAKE", "W": "JUMP", "V": "CAM", "Q": "the weapon button", "O": "OUTPOST",
    "TAB": "SCAN", "SPACE": "FIRE", "F": "GUN", "ESC": "pause", "ESCAPE": "pause", "ENTER": "tap",
    "RETURN": "tap",
}
WHOLE = {
    "Arrow keys or A/D to walk, W or Up to jump, hold it to use the jetpack. [E] boards the rocket.":
        "Walk with the left stick. JUMP jumps - hold it in the air for the jetpack. "
        "The action button boards the rocket.",
}
_PRESS = re.compile(r"\b([Pp])ress \[([A-Z ]+)\]")
_BRACKET = re.compile(r"\[([A-Z ]{1,10})\]")


def _name(key: str) -> str:
    return BUTTONS.get(key.strip().upper(), key.strip())


def touchify(msg: str) -> str:
    if not msg or ("[" not in msg and "TAB" not in msg and "Enter" not in msg and "click" not in msg):
        return msg
    if msg in WHOLE:
        return WHOLE[msg]
    out = msg.replace("TAB-select", "SCAN-select").replace("click the galaxy map", "tap the galaxy map")
    out = re.sub(r"\b([Pp])ress Enter\b", lambda m: "Tap" if m.group(1) == "P" else "tap", out)
    out = _PRESS.sub(lambda m: ("Tap " if m.group(1) == "P" else "tap ") + _name(m.group(2)), out)
    out = re.sub(r"\bwith \[([A-Z ]+)\]", lambda m: "with " + _name(m.group(1)), out)
    out = re.sub(r"\(\[([A-Z ]+)\]\s*", lambda m: "(" + _name(m.group(1)) + " ", out)   # "([P] autopilot)"
    out = _BRACKET.sub(lambda m: "(" + _name(m.group(1)).replace("the ", "", 1) + ")", out)
    return out
