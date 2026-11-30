"""Phone touch controls (Android only), built around this game's scenes and art.

The HUD itself is the controller wherever it can be: tap the radar for the
galaxy map, the objective for the Logbook, your vitals to heal, your rocket for
the outpost, the prompt to do it, and a planet to target it (tap it again to fly
there on autopilot). Pinch to zoom the camera. Only the core actions get
buttons, drawn as the game's riveted portholes with pixel icons:

* **space**  - stick: the ship turns to face where you point and thrusts (past
  the ring: boost). FIRE, BRAKE, a context button (DOCK / LAND / BOARD ...) only
  when it can be used, and a weapon swap with two guns. No aim assist.
* **foot**   - stick walks. STRIKE, JUMP (hold: jetpack), GUN (hold: charge),
  context (BOARD / ENTER / TALK ...), SWAP with a second melee weapon.
* **room**   - the stronghold puzzle room: four-way stick, USE, LEAVE.
* **menu**   - taps work as clicks; a BACK plate where a screen has no exit.

Everything is sized in millimetres from the phone's screen density.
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
# the pixel icon shown on the context button for each verb
VERB_ICONS = {"DOCK": "ship", "LAND": "planet", "BOARD": "rocket", "ENTER": "door", "DESCEND": "cave",
              "CLIMB": "cave", "TALK": "scroll", "CHAT": "scroll", "OPEN": "vault", "READ": "scroll",
              "FORGE": "star", "ANSWER": "scanner", "HAIL": "scanner", "SALVAGE": "wrench", "PICK": "folder",
              "SECURE": "folder", "CRACK": "ore", "TOUCH": "star", "RING": "star", "CYCLE": "door",
              "KESTREL": "scanner", "USE": "gear"}

# sizes in millimetres (scaled by the "Button size" setting)
MM = {"primary": 6.0, "secondary": 5.0, "context": 5.0, "small": 3.8, "stick": 9.0, "knob": 3.8,
      "edge": 4.0, "gap": 2.4, "pill_w": 7.2, "pill_h": 4.6, "hit": 1.6}


# --- pixel icons drawn in code, in the same style as the UI icon set (16x16, dark outline) ---
_PIXEL_CACHE: dict = {}
PIXEL = ("sword", "boomerang")


def _pixel_icon(name: str) -> pygame.Surface:
    img = pygame.Surface((16, 16), pygame.SRCALPHA)
    px = img.set_at
    if name == "sword":
        for i in range(5, 15):                                   # the blade, edge-lit
            px((i, 15 - i), (225, 242, 255))
            px((i, 16 - i) if 16 - i < 16 else (i, 15 - i), (130, 170, 205))
        px((14, 1), (255, 255, 255))
        for k in range(-2, 3):                                   # the gold crossguard
            px((4 + k, 11 + k), (240, 190, 70))
        px((3, 12), (120, 74, 40))
        px((2, 13), (120, 74, 40))                               # the grip
        px((1, 14), (240, 190, 70))                              # the pommel
    else:                                                        # the plasma boomerang
        arm = [(12, 2), (11, 3), (10, 4), (9, 5), (8, 6), (7, 7), (6, 8)]
        for x, y in arm:
            for dy in (0, 1):
                px((x, y + dy), (120, 220, 255))
                px((x, 16 - y - dy), (120, 220, 255))
        for x, y in arm[2:]:
            px((x, y + 1), (210, 245, 255))
            px((x, 15 - y), (210, 245, 255))
        px((5, 8), (255, 255, 255))
    out = pygame.Surface((16, 16), pygame.SRCALPHA)               # dark 1-px outline, like the icon set
    for x in range(16):
        for y in range(16):
            if img.get_at((x, y)).a:
                continue
            if any(0 <= x + dx < 16 and 0 <= y + dy < 16 and img.get_at((x + dx, y + dy)).a
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                out.set_at((x, y), (10, 12, 18))
    out.blit(img, (0, 0))
    return out


class Button:
    __slots__ = ("bid", "key", "label", "x", "y", "r", "hold", "hi", "icon")

    def __init__(self, bid, key, label, x, y, r, hold=True, hi=False, icon=None):
        self.bid, self.key, self.label, self.x, self.y, self.r = bid, key, label, x, y, r
        self.hold, self.hi, self.icon = hold, hi, icon


class TouchOverlay:
    """Phone touch controls for every scene, plus the BACK pill and pinch zoom."""

    def __init__(self, game: Game):
        self.game = game
        self.enabled = is_android() or config.FORCE_TOUCH      # Android only (see config.FORCE_TOUCH)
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
        self._pinched = False                    # a pinch happened: the fingers' lift is not a tap
        self._taps: dict[int, tuple[float, float, int]] = {}   # free finger -> where/when it went down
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
        verb = (m.group(2).split() or [fallback])[0].strip(".,!:'").upper()
        return key, (verb if 2 <= len(verb) <= 7 else fallback)

    # ------------------------------------------------------------------ layout
    def top_pills(self) -> list[tuple[int, str, pygame.Rect]]:
        """Just a pause button: everything else is a tap on the HUD itself."""
        prof = self.profile()
        if prof not in ("space", "foot", "room"):
            return []
        from . import hud
        size = int(self.mm("pill_h"))
        if prof == "room":
            # the puzzle room fills the screen's height: pause sits in the side column, above the buttons
            btns = self.buttons()
            y = int(min((b.y - b.r for b in btns), default=config.SCREEN_H // 2) - size - 24)
            x = self._mx(config.SCREEN_W - hud.M - size / 2) - size / 2
        else:
            x, y = (hud.CENTER_X0 + hud.CENTER_X1) / 2 - size / 2, hud.M
        return [(pygame.K_ESCAPE, "II", pygame.Rect(int(x), int(y), size, size))]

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
        ctx_icon = VERB_ICONS.get(ctx[1], "play") if ctx else None
        if prof == "space":
            from ..systems.items import WEAPONS
            gun = WEAPONS.get(st.weapon, {}).get("icon", "w_blaster") if st is not None else "w_blaster"
            out.append(Button("fire", pygame.K_SPACE, "FIRE", px, py, r1, icon=gun))   # the gun you're using
            out.append(Button("brake", pygame.K_s, "BRAKE", *self._polar(180, d2), r2, icon="engine"))
            if ctx:
                out.append(Button("ctx", ctx[0], ctx[1], *self._polar(270, r1 + rc + gap), rc, hold=False, hi=True,
                                  icon=ctx_icon))
            if st is not None and len(st.weapons) > 1:
                owned = [w for w in WEAPONS if w in st.weapons]
                nxt = owned[(owned.index(st.weapon) + 1) % len(owned)] if st.weapon in owned else owned[0]
                icon = WEAPONS.get(nxt, {}).get("icon", "w_blaster")           # the gun you'd switch to
                out.append(Button("weapon", pygame.K_q, "SWAP", *self._polar(225, d2 * 1.2), rs, hold=False,
                                  icon=icon))
            return out
        if prof == "room":
            out.append(Button("use", pygame.K_e, (ctx[1] if ctx else "USE"), px, py, r1, hold=False, hi=bool(ctx),
                              icon=ctx_icon or "scroll"))
            out.append(Button("leave", pygame.K_q, "LEAVE", *self._polar(180, r1 + rs + gap), rs, hold=False,
                              icon="door"))
            return out
        # on foot
        name = type(top).__name__
        melee = getattr(st, "foot_weapon", "sword") if st is not None else "sword"
        out.append(Button("strike", pygame.K_SPACE, "STRIKE", px, py, r1, icon=melee if melee in PIXEL else "sword"))
        out.append(Button("jump", pygame.K_w, "JUMP", *self._polar(180, d2), r2, icon="suit"))
        out.append(Button("gun", pygame.K_f, "GUN", *self._polar(270, d2), r2, icon="w_blaster"))
        if ctx and name != "BossScene":
            out.append(Button("ctx", ctx[0], ctx[1], *self._polar(225, d2 * 1.22), rc, hold=False, hi=True,
                              icon=ctx_icon))
        if name in ("SurfaceScene", "CaveScene") and st is not None and (
                "boomerang" in st.weapons or "spear" in st.weapons):
            gx, gy = self._polar(270, d2)
            out.append(Button("swap", pygame.K_q, "SWAP", gx, gy - r2 - gap - rs, rs, hold=False,
                              icon="boomerang" if melee == "sword" else "sword"))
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
            self._pos[fid] = (px, py)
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
        key = self._hud_tap(px, py, prof)
        if key is not None:                      # the HUD itself is the button
            self._fingers[fid] = "hud"
            self._tap_key(key)
            self.buzz(10)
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
        self._taps[fid] = (px, py, pygame.time.get_ticks())
        self._update_pinch(prof)

    def _hud_tap(self, px, py, prof) -> int | None:
        """What tapping this part of the HUD does: the key it stands for, or None."""
        from . import hud
        name = type(self.game.scenes.top).__name__
        logbook = name not in ("BossScene", "StrongholdScene")
        actions = {"prompt": self._context()[0] if self._context() else None}
        if prof == "space":
            actions.update(radar=pygame.K_m, location=pygame.K_m, objective=pygame.K_b, relics=pygame.K_b)
        else:
            actions.update(heal=pygame.K_h, rocket=pygame.K_o)
            if logbook:
                actions.update(objective=pygame.K_b, relics=pygame.K_b, location=pygame.K_b)
        for zone in ("prompt", "rocket", "radar", "heal", "objective", "relics", "location"):
            r = hud.TAP_ZONES.get(zone)
            if r is not None and actions.get(zone) is not None and r.collidepoint(px, py):
                return actions[zone]
        return None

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
        start = self._taps.pop(fid, None)
        if w == "free" and start is not None and not self._pinched and self.profile() == "space":
            # a quick tap on the world: target a planet (tap it again: autopilot)
            x0, y0, t0 = start
            x1, y1 = self._pos.get(fid, (x0, y0))
            if math.hypot(x1 - x0, y1 - y0) < self.mm("hit") * 2 and pygame.time.get_ticks() - t0 < 450:
                top = self.game.scenes.top
                if hasattr(top, "tap_body") and top.tap_body((x1, y1)):
                    self.buzz(10)
        if not any(v == "free" for v in self._fingers.values()):
            self._pinched = False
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
        self._pinched = True                          # two fingers: never a tap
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
        self._taps.clear()
        self._release_joy()
        self._pinch = None
        self._pinched = False

    # ------------------------------------------------------------------ haptics
    def buzz(self, ms: int) -> None:
        if getattr(self.game.settings, "haptics", True):
            from ..core import android
            android.vibrate(ms)

    # ------------------------------------------------------------------ frame
    HINTS = {
        "space": ("touch_space", "Phone controls: point the stick where you want to fly. Tap a planet to target it, tap "
                                 "it again for autopilot. Tap the radar for the galaxy map, the objective for the "
                                 "Logbook. Pinch to zoom."),
        "foot": ("touch_foot", "On foot: the stick walks, JUMP jumps (hold it in the air for the jetpack). Tap your "
                               "vitals to heal, the objective for the Logbook, and your rocket for the outpost."),
    }

    def update(self, _dt: float) -> None:
        prof = self.profile()
        if self.active and prof in self.HINTS and self.game.state is not None and not self.game.dialogue.active \
                and not self.game.scenes.transitioning:
            hid, line = self.HINTS[prof]
            self.game.hint(hid, line)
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
                self._draw_back(surf, self._back_rect())
            return
        if prof not in ("space", "foot", "room"):
            return
        alpha = getattr(self.game.settings, "touch_opacity", 0.6)
        if not any(w == "joy" for w in self._fingers.values()):
            self._draw_stick(surf, self.stick_home(), (0, 0, 0), alpha * 0.8, prof)
        else:
            self._draw_stick(surf, self._joy_center or self.stick_home(), self._joy_vec, alpha, prof)
        pressed = {w[4:] for w in self._fingers.values() if w.startswith("btn:")}
        for b in self.buttons():
            self._draw_button(surf, b, b.bid in pressed, alpha)
        for key, _label, rect in self.top_pills():
            self._draw_pause(surf, rect, f"pill:{key}" in self._fingers.values())

    # ------------------------------------------------------------------ drawing (the Console theme)
    _ring_cache: dict = {}

    def _ring(self, d: int) -> pygame.Surface:
        """The theme's riveted porthole ring at diameter ``d``."""
        img = self._ring_cache.get(d)
        if img is None:
            from .text import theme
            src = theme().parts["porthole"].img
            img = self._ring_cache[d] = pygame.transform.scale(src, (d, d))
        return img

    def _icon(self, name: str, size: int) -> pygame.Surface:
        if name in PIXEL:                        # hand-made pixel icons (no art file for these)
            key = (name, size)
            img = _PIXEL_CACHE.get(key)
            if img is None:
                img = _PIXEL_CACHE[key] = pygame.transform.scale(_pixel_icon(name), (size, size))
            return img
        if "/" in name:                          # a sprite (e.g. the boomerang) rather than a UI icon
            return self.game.assets.image(name, size=(size, size))
        from .hud import icon as hud_icon
        return hud_icon(self.game, name, size)

    def _meter(self, b: Button) -> tuple[float, tuple] | None:
        """A live reading for a button's rim: (fraction, colour), or None."""
        top = self.game.scenes.top
        st = self.game.state
        pilot = getattr(top, "pilot", None)
        if b.bid == "gun" and pilot is not None and getattr(pilot, "charge", 0) > 0.1:
            from ..surface.player import CHARGE_TIME
            return min(1.0, pilot.charge / CHARGE_TIME), (255, 214, 90)          # blaster charging
        if b.bid == "jump" and pilot is not None and st is not None:
            frac = pilot.jet / max(0.01, st.jetpack_capacity)
            if frac < 0.995:
                return frac, (90, 200, 255)                                     # jetpack fuel
        if b.bid == "fire" and st is not None and st.weapon != "blaster":
            ship = getattr(top, "ship", None)
            if ship is not None and ship.fire_timer > 0.05:
                return 1 - min(1.0, ship.fire_timer / 0.85), (255, 150, 90)     # missile reloading
        return None

    @staticmethod
    def _pips(img, c, radius: int, frac: float, color, total: int = 24) -> None:
        """A ring of square pixel pips (a gauge), clockwise from the top."""
        lit = int(round(frac * total))
        for k in range(total):
            a = -math.pi / 2 + k / total * math.tau
            x = int(c[0] + math.cos(a) * radius) // 2 * 2
            y = int(c[1] + math.sin(a) * radius) // 2 * 2
            col = (*color, 255) if k < lit else (20, 34, 40, 200)
            img.fill((8, 10, 14, 255), (x - 3, y - 3, 6, 6))
            img.fill(col, (x - 2, y - 2, 4, 4))

    _btn_cache: dict = {}

    def _draw_button(self, surf, b: Button, active: bool, alpha: float) -> None:
        """Blit a button's finished image; it is only re-rendered when what it shows changes."""
        meter = self._meter(b)
        total = 24 if b.r > 45 else 18
        lit = int(round(meter[0] * total)) if meter else -1
        pulse = int((0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 170)) * 7) if (b.hi and not active) else 0
        k = 1.0 if (active or b.hi) else round(min(1.0, alpha + 0.4), 2)
        key = (int(b.r), b.label, b.icon, active, b.hi, pulse, lit, meter[1] if meter else None, k)
        img = self._btn_cache.get(key)
        if img is None:
            if len(self._btn_cache) > 300:
                self._btn_cache.clear()
            img = self._btn_cache[key] = self._render_button(b, active, pulse / 7, lit, total,
                                                             meter[1] if meter else None, k)
        w = img.get_width()                       # the disc is w x w, centred on the button; the tag hangs below
        surf.blit(img, (int(b.x) - w // 2, int(b.y) - w // 2))

    def _render_button(self, b: Button, active: bool, pulse: float, lit: int, total: int, mcol, k: float):
        from . import pixelfont
        from .text import theme
        th = theme()
        r = int(b.r)
        pad = 12
        size = r * 2 + pad * 2
        img = pygame.Surface((size, size + 22), pygame.SRCALPHA)       # room below for the name tag
        disc = pygame.Surface((size, size), pygame.SRCALPHA)
        c = (size // 2, size // 2)
        # the glass: dark teal (amber when pressed), with a sheen like the radar's
        pygame.draw.circle(disc, (*th.c["glass"], 235) if not active else (92, 70, 18, 245), c, r - 3)
        pygame.draw.circle(disc, (*th.c["glass2"], 255) if not active else (150, 116, 34, 255), c, int(r * 0.78))
        sheen = pygame.Rect(0, 0, int(r * 1.3), int(r * 1.3))
        sheen.center = (c[0] - r // 6, c[1] - r // 6)
        pygame.draw.arc(disc, (255, 255, 255, 60), sheen, math.radians(100), math.radians(170), 3)
        if b.hi or active:                       # the action button breathes gold; a press glows
            kk = pulse if not active else 1.0
            pygame.draw.circle(disc, (*th.c["accent"], int(120 + 120 * kk)), c, r + 4, 4)
        ring = self._ring(r * 2)
        disc.blit(ring, ring.get_rect(center=c))
        if lit >= 0 and mcol is not None:
            self._pips(disc, c, r + 7, lit / total, mcol, total)
        if b.icon:
            isz = max(16, int(r * (0.95 if r > 45 else 1.05)) // 4 * 4)
            ic = self._icon(b.icon, isz)
            disc.blit(ic, ic.get_rect(center=(c[0], c[1] - 3 + (2 if active else 0))))
        if k < 1.0:
            disc.set_alpha(int(255 * k))
        img.blit(disc, (0, 0))
        # a brass name tag pinned to the porthole's lower rim (like the dialogue nameplates)
        gold = active or b.hi
        tw = pixelfont.width(b.label, 2)
        tag = pygame.Rect(0, 0, tw + 18, 22)
        tag.midtop = (size // 2, c[1] + r - 12)
        th.parts["plate_gold" if gold else "chip"].draw(img, tag)
        pixelfont.draw(img, b.label, (tag.centerx, tag.centery + 1), 2,
                       th.c["accent"] if gold else th.c["text"], "center")
        return img

    def _draw_pause(self, surf, rect: pygame.Rect, active: bool) -> None:
        from .text import theme
        th = theme()
        th.parts["iconbtn_sel" if active else "iconbtn"].draw(surf, rect)
        col = th.c["accent"] if active else th.c["text"]
        h = rect.h // 2
        w = max(4, rect.w // 9) // 2 * 2
        for dx in (-w - 3, 3):
            surf.fill(col, (rect.centerx + dx, rect.centery - h // 2, w, h))

    def _draw_back(self, surf, rect: pygame.Rect) -> None:
        from . import pixelfont
        from .text import theme
        th = theme()
        th.plate(surf, rect, gold=True)
        ic = self._icon("door", 28)
        surf.blit(ic, ic.get_rect(midleft=(rect.x + 10, rect.centery)))
        pixelfont.draw(surf, "BACK", (rect.x + 46, rect.centery), 2, th.c["accent"], "midleft", outline=(8, 8, 14))

    def _draw_stick(self, surf, center, vec, alpha: float, prof: str) -> None:
        from .text import theme
        th = theme()
        R, kr = int(self.mm("stick")), int(self.mm("knob"))
        cx, cy = int(center[0]), int(center[1])
        ux, uy, mag = vec
        steering = prof == "space" and self.steer is not None
        boost = steering and mag > 1.0
        size = R * 2 + 24
        heading = None
        if prof == "space":
            ship = getattr(self.game.scenes.top, "ship", None)
            heading = int(ship.angle // 10) * 10 if ship is not None else None
        level = round(min(1.0, alpha + (0.4 if mag > 0 else 0.15)), 2)
        key = ("stick", R, prof, boost, heading, level)
        base = self._btn_cache.get(key)
        if base is None:
            base = self._btn_cache[key] = self._render_stick_base(R, size, prof, boost, heading, level)
        surf.blit(base, (cx - size // 2, cy - size // 2))
        k = min(1.0, mag)
        nx = cx + int(ux * k * R * 0.6)
        ny = cy if prof == "foot" else cy + int(uy * k * R * 0.6)
        moving = mag > 0.22
        pygame.draw.circle(surf, th.c["glass2"] if not moving else (110, 88, 26), (nx, ny), kr)
        knob = self._ring(kr * 2)
        surf.blit(knob, knob.get_rect(center=(nx, ny)))
        th.lamp(surf, (nx, ny), on=moving)

    def _render_stick_base(self, R, size, prof, boost, heading, level):
        from .text import theme
        th = theme()
        base = pygame.Surface((size, size), pygame.SRCALPHA)
        c = (size // 2, size // 2)
        pygame.draw.circle(base, (*th.c["glass"], 190), c, R - 4)
        pygame.draw.circle(base, (*th.c["glass_line"], 120), c, R // 2, 2)
        if boost:                                # past the ring: the boost zone lights up
            pygame.draw.circle(base, (*th.c["accent"], 235), c, R + 6, 5)
        ring = self._ring(R * 2)
        base.blit(ring, ring.get_rect(center=c))
        dim = (*th.c["dim"], 220)
        dirs = [(-1, 0), (1, 0)] if prof == "foot" else [(-1, 0), (1, 0), (0, -1), (0, 1)]
        for dx, dy in dirs:                      # pixel chevrons: which ways this stick moves you
            x0, y0 = c[0] + dx * int(R * 0.66), c[1] + dy * int(R * 0.66)
            for k in range(4):
                o = (3 - k) * 2
                if dx:
                    base.fill(dim, (x0 + dx * o, y0 - k * 2 - 1, 2, 2))
                    base.fill(dim, (x0 + dx * o, y0 + k * 2 - 1, 2, 2))
                else:
                    base.fill(dim, (x0 - k * 2 - 1, y0 + dy * o, 2, 2))
                    base.fill(dim, (x0 + k * 2 - 1, y0 + dy * o, 2, 2))
        if heading is not None:                  # a gold tick on the rim: where the ship's nose points now
            a = math.radians(heading)
            hx, hy = c[0] + math.sin(a) * (R - 10), c[1] - math.cos(a) * (R - 10)
            base.fill((8, 10, 14, 255), (int(hx) - 5, int(hy) - 5, 10, 10))
            base.fill((*th.c["accent"], 255), (int(hx) - 3, int(hy) - 3, 6, 6))
        base.set_alpha(int(255 * level))
        return base
