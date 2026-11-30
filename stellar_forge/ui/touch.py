"""Phone touch controls, built around this game's scenes.

Everything is sized in millimetres (from the phone's real screen density), so
buttons are the same physical size on every phone and never get huge on a
tablet. Each kind of scene has its own layout:

* **space**  - left stick steers: the ship turns to face where you point and
  thrusts (push past the ring to boost). Right: FIRE (hold), BRAKE (hold),
  a context button (DOCK / LAND / BOARD / ENTER) that only appears when it can
  be used, and a weapon swap when you own more than one gun. Pinch to zoom.
  No aim assist anywhere. "Classic" steering (rotate + thrust) is a setting.
* **foot**   - stick walks left/right only. Right: STRIKE, JUMP (hold in the air
  for the jetpack), GUN (hold to charge), context (BOARD / ENTER / TALK ...),
  and small HEAL / SWAP buttons when they apply. Tap your HP bar to heal.
* **room**   - the stronghold's top-down puzzle room: four-way stick, USE,
  HEAL, LEAVE.
* **menu**   - menus keep working with taps (SDL turns taps into clicks); a
  slim BACK pill sits top-left. The map also pinch-zooms.
* **cinematic** - nothing drawn; the scene handles taps itself.

A slim bar of system buttons (MAP, LOG, SCAN, ...) sits at the top centre,
between the HUD columns; the HUD moves the radar, strip map, prompts and the
dialogue box so nothing is ever under a thumb.
"""
from __future__ import annotations

import importlib.util
import math
import os
import re
from typing import TYPE_CHECKING

import pygame

from .. import config

if TYPE_CHECKING:
    from ..core.game import Game


def is_android() -> bool:
    """Return *True* when running inside a python-for-android environment."""
    if importlib.util.find_spec("android") is not None:
        return True
    return bool(os.environ.get("ANDROID_ARGUMENT") or os.environ.get("P4A_BOOTSTRAP"))


CINEMATIC = {"IntroScene", "ActTwoScene", "BellScene", "CaptionScene", "EndingScene", "CutsceneScene"}
_KEY = re.compile(r"^\[([^\]]+)\]\s*(.*)$")
KEYS = {"E": pygame.K_e, "L": pygame.K_l, "O": pygame.K_o, "H": pygame.K_h, "Q": pygame.K_q}

# sizes in millimetres (scaled by the "Button size" setting)
MM = {"primary": 6.0, "secondary": 5.0, "context": 5.0, "small": 3.8, "stick": 9.0, "knob": 3.8,
      "edge": 4.0, "gap": 2.4, "pill_w": 7.2, "pill_h": 4.6, "hit": 1.6}


class Button:
    __slots__ = ("bid", "key", "label", "x", "y", "r", "hold", "hi", "icon")

    def __init__(self, bid, key, label, x, y, r, hold=True, hi=False, icon=None):
        self.bid, self.key, self.label, self.x, self.y, self.r = bid, key, label, x, y, r
        self.hold, self.hi, self.icon = hold, hi, icon


class TouchOverlay:
    """Phone touch controls for every scene, plus the BACK pill and pinch zoom."""

    def __init__(self, game: Game):
        self.game = game
        self.enabled = is_android()
        self.ppm = 10.6                          # canvas pixels per millimetre (set by calibrate())
        self._fingers: dict[int, str] = {}       # finger id -> "joy" | "btn:<id>" | "pill:<key>" | "free" | "back"
        self._pos: dict[int, tuple[float, float]] = {}
        self.held: set[int] = set()
        self._btn_keys: dict[str, int] = {}      # button id -> key it holds down
        self._stick_keys: set[int] = set()       # keys the stick holds down (classic steering, walking)
        self._joy_center = None
        self._joy_vec = (0.0, 0.0, 0.0)          # dx, dy (unit), magnitude (1 = ring edge)
        self.steer: tuple[float, float, float] | None = None   # direction steering for space
        self._pinch: float | None = None
        self.eat_mouse = False                   # drop the click SDL makes from a tap we already used
        self._last_layout: list[Button] = []
        self.calibrate()

    # ------------------------------------------------------------------ sizing
    def calibrate(self, display_px: tuple[int, int] | None = None) -> None:
        """Work out canvas pixels per millimetre from the phone's real screen size."""
        from ..core import android
        if display_px is None:
            d = getattr(self.game, "_display", None)
            display_px = d.get_size() if d is not None else (config.SCREEN_W, config.SCREEN_H)
        self.ppm = config.SCREEN_H / android.screen_mm(display_px)

    def mm(self, name: str) -> float:
        size = getattr(self.game.settings, "touch_size", 1.0)
        k = size if name not in ("edge", "gap", "hit") else 1.0
        return MM[name] * self.ppm * k

    @property
    def active(self) -> bool:
        """Hidden while a gamepad is plugged in."""
        return self.enabled and not self.game.input.connected

    def _left_handed(self) -> bool:
        return bool(getattr(self.game.settings, "touch_left_handed", False))

    def _mx(self, x: float) -> float:
        """Mirror an x coordinate for the left-handed layout."""
        return config.SCREEN_W - x if self._left_handed() else x

    # ------------------------------------------------------------------ profile
    def profile(self) -> str:
        top = self.game.scenes.top
        if top is None:
            return "none"
        name = type(top).__name__
        if name in CINEMATIC:
            return "cinematic"
        if getattr(top, "menu", False):
            return "menu"
        if name == "SpaceScene":
            return "space"
        if name == "StrongholdScene":
            return "room"
        if getattr(top, "on_foot", False):
            return "foot"
        return "none"

    # ------------------------------------------------------------------ context
    def _context(self) -> tuple[int, str] | None:
        """(key, LABEL) for the context button, or None when there is nothing to do here."""
        top = self.game.scenes.top
        prof = self.profile()
        if prof == "space":
            if getattr(top, "near_derelict", None) is not None:
                return pygame.K_e, "BOARD"
            if getattr(top, "near_wormhole", None) is not None:
                return pygame.K_e, "ENTER"
            if getattr(top, "near_forge", None) is not None:
                return pygame.K_e, "FORGE"
            for attr in ("saga_prompt", "event_prompt"):
                p = getattr(top, attr, None)
                if p:
                    return self._from_prompt(p[0] if isinstance(p, (tuple, list)) else p, "ANSWER")
            if getattr(top, "dock_target", None) is not None:
                return pygame.K_e, "DOCK"
            if getattr(top, "land_target", None) is not None:
                return pygame.K_l, "LAND"
            return None
        p = getattr(top, "prompt", None)
        if p:
            return self._from_prompt(p[0] if isinstance(p, (tuple, list)) else p, "USE")
        return None

    @staticmethod
    def _from_prompt(msg: str, fallback: str) -> tuple[int, str] | None:
        m = _KEY.match(str(msg))
        if not m:
            return None
        key = KEYS.get(m.group(1).strip().upper()[:1], pygame.K_e)
        verb = (m.group(2).split() or [fallback])[0].strip(".,!:").upper()
        return key, (verb if 2 <= len(verb) <= 7 else fallback)

    # ------------------------------------------------------------------ layout
    def top_pills(self) -> list[tuple[int, str, pygame.Rect]]:
        """System buttons along the top centre, between the HUD columns."""
        prof = self.profile()
        top = self.game.scenes.top
        items: list[tuple[int, str]] = []
        if prof == "space":
            items = [(pygame.K_m, "MAP"), (pygame.K_b, "LOG"), (pygame.K_TAB, "SCAN"), (pygame.K_v, "CAM")]
            from ..systems.corps import has_contact
            st = self.game.state
            if st is not None and has_contact(st):
                items.append((pygame.K_c, "CORPS"))
            items.append((pygame.K_p, "AUTO"))
        elif prof == "foot":
            if type(top).__name__ != "BossScene":
                items.append((pygame.K_b, "LOG"))
            pilot = getattr(top, "pilot", None)
            if type(top).__name__ == "SurfaceScene" and pilot is not None and abs(pilot.x) < 300:
                items.append((pygame.K_o, "OUTPOST"))
        if prof in ("space", "foot", "room"):
            items.append((pygame.K_ESCAPE, "II"))
        if not items:
            return []
        from . import hud, pixelfont
        h, gap = self.mm("pill_h"), 8
        widths = [max(self.mm("pill_w"), pixelfont.width(label, 2) + 20) for _k, label in items]
        if prof == "room":
            # the puzzle room fills the screen's height: the buttons sit in the side column instead,
            # just above the action buttons
            btns = self.buttons()
            y = int(min((b.y - b.r for b in btns), default=config.SCREEN_H // 2) - h - 24)
            x = self._mx(config.SCREEN_W - hud.M) - (0 if self._left_handed() else sum(widths) + gap * (len(items) - 1))
            out = []
            for (key, label), w in zip(items, widths):
                out.append((key, label, pygame.Rect(int(x), y, int(w), int(h))))
                x += w + gap
            return out
        total = sum(widths) + (len(items) - 1) * gap
        cx = (hud.CENTER_X0 + hud.CENTER_X1) / 2
        x = cx - total / 2
        out = []
        for (key, label), w in zip(items, widths):
            out.append((key, label, pygame.Rect(int(x), hud.M, int(w), int(h))))
            x += w + gap
        return out

    def top_bar_bottom(self) -> int:
        if self.profile() == "room":
            return 0
        pills = self.top_pills() if self.active else []
        return max((r.bottom for _k, _l, r in pills), default=0)

    def _anchor(self) -> tuple[float, float]:
        """Centre of the primary button (bottom-right, or bottom-left when left-handed)."""
        r1 = self.mm("primary")
        e = self.mm("edge")
        return self._mx(config.SCREEN_W - e - r1), config.SCREEN_H - e - r1

    def _polar(self, ang: float, dist: float) -> tuple[float, float]:
        px, py = self._anchor()
        a = math.radians(ang)
        dx = math.cos(a) * dist
        return px + (-dx if self._left_handed() else dx), py + math.sin(a) * dist

    def buttons(self) -> list[Button]:
        prof = self.profile()
        if prof not in ("space", "foot", "room"):
            return []
        top = self.game.scenes.top
        st = self.game.state
        r1, r2, rc, rs = self.mm("primary"), self.mm("secondary"), self.mm("context"), self.mm("small")
        gap = self.mm("gap")
        px, py = self._anchor()
        d2 = r1 + r2 + gap
        out: list[Button] = []
        ctx = self._context()
        if prof == "space":
            out.append(Button("fire", pygame.K_SPACE, "FIRE", px, py, r1))
            out.append(Button("brake", pygame.K_s, "BRAKE", *self._polar(180, d2), r2))
            if ctx:
                out.append(Button("ctx", ctx[0], ctx[1], *self._polar(270, r1 + rc + gap), rc, hold=False, hi=True))
            if st is not None and len(st.weapons) > 1:
                from ..systems.items import WEAPONS
                icon = WEAPONS.get(st.weapon, {}).get("icon")
                out.append(Button("weapon", pygame.K_q, "GUN", *self._polar(225, d2 * 1.2), rs, hold=False,
                                  icon=icon))
            return out
        if prof == "room":
            out.append(Button("use", pygame.K_e, (ctx[1] if ctx else "USE"), px, py, r1, hold=False, hi=bool(ctx)))
            out.append(Button("leave", pygame.K_q, "LEAVE", *self._polar(180, r1 + rs + gap), rs, hold=False))
            if st is not None and st.medkits > 0:
                out.append(Button("heal", pygame.K_h, "HEAL", *self._polar(270, r1 + rs + gap), rs, hold=False))
            return out
        # on foot
        name = type(top).__name__
        out.append(Button("strike", pygame.K_SPACE, "STRIKE", px, py, r1))
        out.append(Button("jump", pygame.K_w, "JUMP", *self._polar(180, d2), r2))
        out.append(Button("gun", pygame.K_f, "GUN", *self._polar(270, d2), r2))
        if ctx and name != "BossScene":
            out.append(Button("ctx", ctx[0], ctx[1], *self._polar(225, d2 * 1.22), rc, hold=False, hi=True))
        gx, gy = self._polar(270, d2)
        sy = gy - r2 - gap - rs
        if st is not None and st.medkits > 0 and st.pilot_hp < st.max_pilot_hp:
            out.append(Button("heal", pygame.K_h, f"HEAL {st.medkits}", gx, sy, rs, hold=False))
        if name in ("SurfaceScene", "CaveScene") and st is not None and (
                "boomerang" in st.weapons or "spear" in st.weapons):
            out.append(Button("swap", pygame.K_q, "SWAP", gx + (rs * 2 + gap) * (1 if self._left_handed() else -1),
                              sy, rs, hold=False))
        return out

    def stick_home(self) -> tuple[float, float]:
        R = self.mm("stick")
        e = self.mm("edge")
        return self._mx(e + R + 6), config.SCREEN_H - e - R

    def reserved(self) -> tuple[int, int]:
        """Width the controls take at the bottom-left and bottom-right of the screen (for the HUD)."""
        if not self.active or self.profile() not in ("space", "foot", "room"):
            return 0, 0
        btns = self.buttons()
        if btns:
            if self._left_handed():
                cluster = int(max(b.x + b.r for b in btns)) + 8
            else:
                cluster = int(config.SCREEN_W - min(b.x - b.r for b in btns)) + 8
        else:
            cluster = 0
        stick = int(self.mm("stick") * 2 + self.mm("edge") + 16)
        return (cluster, stick) if self._left_handed() else (stick, cluster)

    def _back_rect(self) -> pygame.Rect:
        w, h = int(self.mm("pill_w") * 1.5), int(self.mm("pill_h"))
        return pygame.Rect(10, 10, w, h)

    def _show_back_pill(self) -> bool:
        top = self.game.scenes.top
        # scenes with their own way out on screen (the map's Close, the station's Undock) opt out
        return self.profile() == "menu" and type(top).__name__ not in ("TitleScene",) and \
            getattr(top, "touch_back", True)

    # ------------------------------------------------------------------ events
    def handle_event(self, event: pygame.event.Event) -> bool:
        """Process a FINGER* event. Returns True if consumed."""
        if not self.active:
            return False
        t = event.type
        if t not in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION):
            return False
        if hasattr(self.game, "norm_to_canvas"):
            px, py = self.game.norm_to_canvas(event.x, event.y)
        else:
            px, py = event.x * config.SCREEN_W, event.y * config.SCREEN_H
        fid = event.finger_id
        prof = self.profile()
        if t == pygame.FINGERDOWN:
            self._pos[fid] = (px, py)
            self._on_down(fid, px, py, prof)
        elif t == pygame.FINGERMOTION:
            self._pos[fid] = (px, py)
            self._on_move(fid, px, py, prof)
        else:
            self._on_up(fid)
            self._pos.pop(fid, None)
        return True

    def _hit(self, b: Button, px, py) -> bool:
        r = b.r + self.mm("hit")
        return (px - b.x) ** 2 + (py - b.y) ** 2 <= r * r

    def _on_down(self, fid, px, py, prof) -> None:
        self.eat_mouse = False
        if prof in ("menu", "cinematic", "none"):
            if prof == "menu" and self._show_back_pill() and self._back_rect().inflate(16, 16).collidepoint(px, py):
                self._fingers[fid] = "back"
                self.eat_mouse = True
                self._tap_key(pygame.K_ESCAPE)
                self.buzz(10)
                return
            self._fingers[fid] = "free"
            top = self.game.scenes.top
            if prof == "cinematic" and type(top).__name__ != "IntroScene":
                self._tap_key(pygame.K_RETURN)       # cutscenes listen for Enter: a tap is Enter
            self._update_pinch(prof)
            return
        for key, _lbl, rect in self.top_pills():
            if rect.inflate(10, int(self.mm("hit") * 2)).collidepoint(px, py):
                self._fingers[fid] = f"pill:{key}"
                self._tap_key(key)
                self.buzz(10)
                return
        for b in self.buttons():
            if self._hit(b, px, py):
                self._fingers[fid] = f"btn:{b.bid}"
                if b.hold:
                    self._btn_keys[b.bid] = b.key
                    self._press(b.key)
                else:
                    self._tap_key(b.key)
                self.buzz(12)
                return
        from . import hud
        if hud.TAP_ZONES.get("heal") and hud.TAP_ZONES["heal"].collidepoint(px, py) and prof == "foot":
            self._fingers[fid] = "hud"
            self._tap_key(pygame.K_h)
            return
        if hud.TAP_ZONES.get("objective") and hud.TAP_ZONES["objective"].collidepoint(px, py):
            self._fingers[fid] = "hud"
            hud.OBJECTIVE["expanded"] = not hud.OBJECTIVE["expanded"]
            return
        if hud.TAP_ZONES.get("prompt") and hud.TAP_ZONES["prompt"].collidepoint(px, py):
            ctx = self._context()
            if ctx:
                self._fingers[fid] = "hud"
                self._tap_key(ctx[0])
                return
        if self.game.dialogue.active and not self._in_stick_zone(px, py):
            self._fingers[fid] = "hud"
            self.game.dialogue.advance()
            return
        if self._in_stick_zone(px, py) and "joy" not in self._fingers.values():
            self._fingers[fid] = "joy"
            R = self.mm("stick")
            floating = getattr(self.game.settings, "touch_float_stick", True)
            if floating:
                cx = max(R + 8, min(config.SCREEN_W - R - 8, px))
                cy = max(R + 8, min(config.SCREEN_H - R - 8, py))
                self._joy_center = (cx, cy)
            else:
                self._joy_center = self.stick_home()
            self._update_joy(px, py, prof)
            return
        self._fingers[fid] = "free"
        self._update_pinch(prof)

    def _in_stick_zone(self, px, py) -> bool:
        x = px if not self._left_handed() else config.SCREEN_W - px
        return x < config.SCREEN_W * 0.42 and py > config.SCREEN_H * 0.42

    def _on_move(self, fid, px, py, prof) -> None:
        w = self._fingers.get(fid)
        if w == "joy":
            self._update_joy(px, py, prof)
        elif w == "free":
            self._update_pinch(prof)
        elif w and w.startswith("btn:"):
            # sliding off a held button lets go of it (like real buttons)
            bid = w[4:]
            b = next((b for b in self.buttons() if b.bid == bid), None)
            if b is None or not self._hit(b, px, py) and math.hypot(px - b.x, py - b.y) > b.r * 2.2:
                self._release_btn(bid)
                self._fingers[fid] = "free"

    def _on_up(self, fid) -> None:
        w = self._fingers.pop(fid, None)
        if w == "joy":
            self._release_joy()
        elif w and w.startswith("btn:"):
            self._release_btn(w[4:])
        if sum(1 for v in self._fingers.values() if v == "free") < 2:
            self._pinch = None

    def _release_btn(self, bid: str) -> None:
        key = self._btn_keys.pop(bid, None)
        if key is not None and key not in self._btn_keys.values() and key not in self._stick_keys:
            self._release(key)

    # --- pinch ------------------------------------------------------------
    def _update_pinch(self, prof) -> None:
        top = self.game.scenes.top
        if prof != "space" and type(top).__name__ != "MapScene":
            return
        free = [self._pos[f] for f, w in self._fingers.items() if w == "free" and f in self._pos]
        if len(free) < 2:
            self._pinch = None
            return
        d = math.dist(free[0], free[1])
        if self._pinch is None:
            self._pinch = d
            return
        ratio = d / max(1.0, self._pinch)
        if ratio > 1.3:
            self._tap_key(pygame.K_EQUALS)            # fingers apart: closer camera
            self._pinch = d
        elif ratio < 0.77:
            self._tap_key(pygame.K_MINUS)
            self._pinch = d

    # --- virtual keys -----------------------------------------------------
    def _post(self, kind, key) -> None:
        pygame.event.post(pygame.event.Event(kind, key=key, mod=0, unicode="", scancode=0, from_touch=True))

    def _tap_key(self, key: int) -> None:
        self._post(pygame.KEYDOWN, key)
        self._post(pygame.KEYUP, key)

    def _press(self, key: int) -> None:
        if key not in self.held:
            self.held.add(key)
            self._post(pygame.KEYDOWN, key)

    def _release(self, key: int) -> None:
        if key in self.held:
            self.held.discard(key)
            self._post(pygame.KEYUP, key)

    # --- joystick -----------------------------------------------------------
    def _update_joy(self, px, py, prof) -> None:
        jcx, jcy = self._joy_center or self.stick_home()
        R = self.mm("stick")
        dx, dy = (px - jcx) / R, (py - jcy) / R
        mag = math.hypot(dx, dy)
        ux, uy = (dx / mag, dy / mag) if mag > 1e-6 else (0.0, 0.0)
        self._joy_vec = (ux, uy, min(1.4, mag))
        steer_dir = prof == "space" and getattr(self.game.settings, "touch_steer", "direction") == "direction"
        dead = 0.22
        want: set[int] = set()
        if steer_dir:
            self.steer = (ux, uy, mag) if mag > dead else None
        else:
            self.steer = None
            if dx < -dead:
                want.add(pygame.K_a)
            if dx > dead:
                want.add(pygame.K_d)
            if prof in ("space", "room"):           # space classic and the top-down room: four ways
                if dy < -dead:
                    want.add(pygame.K_w)
                if dy > dead:
                    want.add(pygame.K_s)
            # on foot the stick only walks: JUMP is its own button
        for k in (pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d):
            if k in want:
                self._stick_keys.add(k)
                self._press(k)
            elif k in self._stick_keys:
                self._stick_keys.discard(k)
                if k not in self._btn_keys.values():
                    self._release(k)

    def _release_joy(self) -> None:
        self._joy_vec = (0.0, 0.0, 0.0)
        self.steer = None
        self._joy_center = None
        for k in list(self._stick_keys):
            self._stick_keys.discard(k)
            if k not in self._btn_keys.values():
                self._release(k)

    def reset(self) -> None:
        """Let go of everything (scene changes, app pause)."""
        for k in list(self.held):
            self._release(k)
        self._fingers.clear()
        self._btn_keys.clear()
        self._pos.clear()
        self._release_joy()
        self._pinch = None

    # ------------------------------------------------------------------ haptics
    def buzz(self, ms: int) -> None:
        if getattr(self.game.settings, "haptics", True):
            from ..core import android
            android.vibrate(ms)

    # ------------------------------------------------------------------ frame
    def update(self, _dt: float) -> None:
        prof = self.profile()
        if prof not in ("space", "foot", "room") and (self.held or self._fingers):
            # a menu or cutscene opened while a finger was down: never leave a key stuck
            if any(w == "joy" or w.startswith("btn:") for w in self._fingers.values()) or self.held:
                self.reset()

    def draw(self, surf: pygame.Surface) -> None:
        if not self.active:
            return
        prof = self.profile()
        if prof == "menu":
            if self._show_back_pill():
                self._draw_pill(surf, self._back_rect(), "< BACK", False, gold=True)
            return
        if prof not in ("space", "foot", "room"):
            return
        alpha = getattr(self.game.settings, "touch_opacity", 0.6)
        if not any(w == "joy" for w in self._fingers.values()):
            self._draw_stick(surf, self.stick_home(), (0, 0, 0), alpha * 0.7, prof)
        else:
            self._draw_stick(surf, self._joy_center or self.stick_home(), self._joy_vec, alpha, prof)
        pressed = {w[4:] for w in self._fingers.values() if w.startswith("btn:")}
        for b in self.buttons():
            self._draw_button(surf, b, b.bid in pressed, alpha)
        for key, label, rect in self.top_pills():
            self._draw_pill(surf, rect, label, f"pill:{key}" in self._fingers.values(), gold=False)

    # ------------------------------------------------------------------ drawing
    def _draw_button(self, surf, b: Button, active: bool, alpha: float) -> None:
        from .text import text as draw_text
        r = int(b.r)
        a = int(255 * min(1.0, alpha + (0.3 if active else 0.12 if b.hi else 0)))
        circle = pygame.Surface((r * 2 + 6, r * 2 + 6), pygame.SRCALPHA)
        if active:
            fill, border, tcol = (255, 210, 100, a), (255, 240, 180, 240), (30, 22, 12)
        elif b.hi:
            fill, border, tcol = (30, 105, 125, a), (130, 245, 255, 235), (240, 255, 255)
        else:
            fill, border, tcol = (14, 24, 44, int(a * 0.8)), (150, 190, 230, int(min(255, a + 40))), (230, 240, 255)
        c = (r + 3, r + 3)
        pygame.draw.circle(circle, fill, c, r)
        pygame.draw.circle(circle, border, c, r, 3)
        surf.blit(circle, (int(b.x) - r - 3, int(b.y) - r - 3))
        if b.icon:
            from .hud import icon as hud_icon
            ic = hud_icon(self.game, b.icon, int(r * 0.9))
            surf.blit(ic, ic.get_rect(center=(int(b.x), int(b.y))))
            return
        size = 17 if r >= 50 and len(b.label) <= 6 else 13
        draw_text(surf, b.label, (int(b.x), int(b.y)), size, tcol, anchor="center", bold=True, outline=not active)

    def _draw_pill(self, surf, rect: pygame.Rect, label: str, active: bool, gold: bool = False) -> None:
        from .text import text as draw_text
        box = pygame.Surface(rect.size, pygame.SRCALPHA)
        if active:
            fill, border, tcol = (255, 210, 100, 220), (255, 240, 180, 240), (30, 22, 12)
        elif gold:
            fill, border, tcol = (40, 56, 86, 215), (255, 210, 110, 230), (255, 235, 160)
        else:
            fill, border, tcol = (12, 22, 40, 170), (120, 165, 210, 190), (220, 235, 250)
        pygame.draw.rect(box, fill, box.get_rect(), border_radius=8)
        pygame.draw.rect(box, border, box.get_rect(), 2, border_radius=8)
        surf.blit(box, rect.topleft)
        if label == "II":                        # a pause glyph rather than letters
            h = rect.h // 2
            for dx in (-6, 4):
                surf.fill(tcol, (rect.centerx + dx, rect.centery - h // 2, 4, h))
            return
        draw_text(surf, label, rect.center, 13, tcol, anchor="center", bold=True)

    def _draw_stick(self, surf, center, vec, alpha: float, prof: str) -> None:
        R, kr = int(self.mm("stick")), int(self.mm("knob"))
        cx, cy = int(center[0]), int(center[1])
        ux, uy, mag = vec
        ring = pygame.Surface((R * 2 + 8, R * 2 + 8), pygame.SRCALPHA)
        boost = prof == "space" and mag > 1.0 and self.steer is not None
        pygame.draw.circle(ring, (16, 28, 48, int(90 * alpha / 0.6)), (R + 4, R + 4), R)
        pygame.draw.circle(ring, (255, 200, 110, 220) if boost else (150, 190, 230, int(150 * alpha / 0.6)),
                           (R + 4, R + 4), R, 3 if boost else 2)
        if prof == "foot":                       # on foot the stick only walks: show the axis
            pygame.draw.line(ring, (150, 190, 230, int(90 * alpha / 0.6)), (12, R + 4), (R * 2 - 4, R + 4), 2)
        surf.blit(ring, (cx - R - 4, cy - R - 4))
        k = min(1.0, mag)
        if prof == "foot":
            nx, ny = cx + int(ux * k * R * 0.62), cy
        else:
            nx, ny = cx + int(ux * k * R * 0.62), cy + int(uy * k * R * 0.62)
        nub = pygame.Surface((kr * 2 + 4, kr * 2 + 4), pygame.SRCALPHA)
        col = (255, 215, 110, 210) if mag > 0.22 else (160, 200, 235, int(170 * alpha / 0.6))
        pygame.draw.circle(nub, col, (kr + 2, kr + 2), kr)
        pygame.draw.circle(nub, (235, 245, 255, 220), (kr + 2, kr + 2), kr, 2)
        surf.blit(nub, (nx - kr - 2, ny - kr - 2))
