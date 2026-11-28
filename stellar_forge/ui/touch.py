"""Phone-native touch-screen controls for Android (and desktop testing).

Designed like real mobile action games:
* **Left floating/anchored joystick**: steer & thrust in space; walk & jump on foot.
* **Clean 3-button right cluster**:
  - Primary big button: ``FIRE`` (space) / ``STRIKE`` or ``GUN`` (on foot)
  - Secondary button: ``BOOST`` (space) / ``JUMP`` (on foot)
  - One Smart Context button that automatically becomes ``DOCK``, ``BOARD``,
    ``LAND``, ``ENTER``, ``OPEN``, ``TALK``, ``HEAL``, or ``AUTO``/``GUN`` so
    there is never button ambiguity.
* **Compact top pills**: ``MAP``, ``LOG``, ``CAM``, and ``||`` (Pause).
* **Tap-World-to-Interact**: tapping the ship/rocket, planet, cave, NPC, or
  bottom prompt directly interacts (``E`` / ``L``).
* **Universal ``<- BACK`` pill** on every overlay/menu (Map, Logbook, Station,
  Settings, Pause, etc.) so there is always a clear way back on phones.
"""
from __future__ import annotations

import importlib.util
import math
import os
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


# ---------------------------------------------------------------------------
# Styling & geometry (anchors adapt dynamically to config.SCREEN_W)
# ---------------------------------------------------------------------------
_JOY_R = 82
_JOY_DEAD = 0.22
_JOY_CX = 148
_JOY_CY = config.SCREEN_H - 165

_ALPHA = 125
_ALPHA_PRESSED = 195


class TouchOverlay:
    """Phone-friendly touch controls + universal Back pill + tap-world interact."""

    def __init__(self, game: Game):
        self.game = game
        self.enabled = is_android()
        # finger_id -> widget descriptor ("joy", "btn:<key>", "back")
        self._fingers: dict[int, str] = {}
        self._joy_center = [_JOY_CX, _JOY_CY]
        self._joy_dx = 0.0
        self._joy_dy = 0.0
        self.held: set[int] = set()

    # ------------------------------------------------------------------
    # Dynamic anchors (safe for 1280..1920 wide phone screens)
    # ------------------------------------------------------------------
    def _back_rect(self) -> pygame.Rect:
        return pygame.Rect(config.SCREEN_W - 142, config.SCREEN_H - 58, 124, 42)

    def _top_pills(self) -> list[tuple[int, str, pygame.Rect]]:
        cx = config.SCREEN_W // 2
        y = 64  # sits cleanly under the strip map / top edge
        if not getattr(self.game.scenes.top, "on_foot", False):
            y = 14
        pills = [
            (pygame.K_m, "MAP", pygame.Rect(cx - 122, y, 56, 32)),
            (pygame.K_b, "LOG", pygame.Rect(cx - 60, y, 56, 32)),
            (pygame.K_v, "CAM", pygame.Rect(cx + 2, y, 56, 32)),
            (pygame.K_ESCAPE, "||", pygame.Rect(cx + 64, y, 48, 32)),
        ]
        return pills

    def _smart_action(self) -> tuple[int, str, bool]:
        """Return (key, label, highlighted) for the single smart context button."""
        top = self.game.scenes.top
        on_foot = getattr(top, "on_foot", False)
        st = self.game.state

        if not on_foot:
            # Space context priority: dock/board/wormhole/forge -> land -> autopilot
            has_e = any(getattr(top, attr, None) is not None for attr in (
                "saga_prompt", "near_forge", "event_prompt",
                "near_derelict", "near_wormhole", "dock_target",
            ))
            if has_e:
                if getattr(top, "near_derelict", None) is not None:
                    return pygame.K_e, "BOARD", True
                if getattr(top, "near_wormhole", None) is not None:
                    return pygame.K_e, "ENTER", True
                return pygame.K_e, "DOCK", True
            if getattr(top, "land_target", None) is not None:
                return pygame.K_l, "LAND", True
            return pygame.K_p, "AUTO", False

        # On foot context priority: active prompt -> heal if hurt -> blaster gun
        prompt = getattr(top, "prompt", None)
        if prompt:
            txt = prompt[0].lower()
            if "board" in txt or "rocket" in txt or "launch" in txt:
                return pygame.K_e, "BOARD", True
            if "cave" in txt or "stronghold" in txt or "descend" in txt or "enter" in txt:
                return pygame.K_e, "ENTER", True
            if "talk" in txt or "hail" in txt:
                return pygame.K_e, "TALK", True
            if "open" in txt or "vault" in txt or "read" in txt or "crack" in txt:
                return pygame.K_e, "OPEN", True
            return pygame.K_e, "USE", True
        if st is not None and st.medkits > 0 and st.pilot_hp < st.max_pilot_hp * 0.75:
            return pygame.K_h, "HEAL", True
        return pygame.K_f, "GUN", False

    def _action_buttons(self) -> list[tuple[int, str, int, int, int, bool]]:
        """Return list of (key, label, x, y, radius, highlighted) on right side."""
        top = self.game.scenes.top
        on_foot = getattr(top, "on_foot", False)
        rx = config.SCREEN_W - 116
        rx2 = config.SCREEN_W - 230
        ry = config.SCREEN_H - 118

        ctx_key, ctx_lbl, ctx_hi = self._smart_action()
        if not on_foot:
            return [
                (pygame.K_SPACE,  "FIRE",  rx,  ry,       48, False),
                (pygame.K_LSHIFT, "BOOST", rx2, ry + 12,  38, False),
                (ctx_key,         ctx_lbl, rx,  ry - 114, 40, ctx_hi),
            ]
        # On foot: Strike/Boomerang, Jump/Jet, Smart Context, and small Weapon Swap
        btns = [
            (pygame.K_SPACE, "STRIKE", rx,  ry,       48, False),
            (pygame.K_w,     "JUMP",   rx2, ry + 12,  38, False),
            (ctx_key,        ctx_lbl,  rx,  ry - 114, 40, ctx_hi),
            (pygame.K_q,     "SWAP",   rx2, ry - 94,  28, False),
        ]
        return btns

    def _in_menu_overlay(self) -> bool:
        top = self.game.scenes.top
        return bool(getattr(top, "menu", False))

    def _show_back_pill(self) -> bool:
        top = self.game.scenes.top
        return self._in_menu_overlay() and type(top).__name__ != "TitleScene"

    # ------------------------------------------------------------------
    # Public event / draw API
    # ------------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event) -> bool:
        """Process a FINGER* event. Returns True if consumed."""
        if not self.enabled:
            return False
        t = event.type
        if t not in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION):
            return False

        if hasattr(self.game, "norm_to_canvas"):
            px, py = self.game.norm_to_canvas(event.x, event.y)
        else:
            px = event.x * config.SCREEN_W
            py = event.y * config.SCREEN_H
        fid = event.finger_id

        # Tap on dialogue box advances active dialogue without blocking controls
        if t == pygame.FINGERDOWN and self.game.dialogue.active:
            if py >= config.SCREEN_H - 175 and abs(px - config.SCREEN_W // 2) <= 450:
                self.game.dialogue.advance()
                return True

        # In menus / Map / Logbook / Station: only intercept the <- BACK pill
        if self._in_menu_overlay():
            if t == pygame.FINGERDOWN and self._show_back_pill():
                if self._back_rect().inflate(18, 18).collidepoint(px, py):
                    self._fingers[fid] = "back"
                    self._tap_key(pygame.K_ESCAPE)
                    return True
            if t == pygame.FINGERUP and self._fingers.get(fid) == "back":
                self._fingers.pop(fid, None)
                return True
            return False

        if t == pygame.FINGERDOWN:
            self._on_down(fid, px, py)
        elif t == pygame.FINGERMOTION:
            self._on_move(fid, px, py)
        elif t == pygame.FINGERUP:
            self._on_up(fid)
        return True

    def update(self, _dt: float) -> None:
        pass

    def draw(self, surf: pygame.Surface) -> None:
        """Draw clean mobile HUD (or universal <- BACK pill on sub-screens)."""
        if not self.enabled:
            return
        if self._in_menu_overlay():
            if self._show_back_pill():
                self._draw_pill(surf, self._back_rect(), "<- BACK", active=False, gold=True)
            return

        pressed = self.held
        self._draw_joystick(surf, pressed)
        for key, label, bx, by, br, hi in self._action_buttons():
            self._draw_button(surf, bx, by, br, label, key in pressed, hi)
        for key, label, rect in self._top_pills():
            self._draw_pill(surf, rect, label, key in pressed, gold=False)

    # ------------------------------------------------------------------
    # Input routing
    # ------------------------------------------------------------------
    def _on_down(self, fid: int, px: float, py: float) -> None:
        # 1. Top compact pills
        for key, _lbl, rect in self._top_pills():
            if rect.inflate(14, 14).collidepoint(px, py):
                self._fingers[fid] = f"btn:{key}"
                self._press(key)
                return

        # 2. Right action buttons
        for key, _lbl, bx, by, br, _hi in self._action_buttons():
            if (px - bx) ** 2 + (py - by) ** 2 <= (br + 14) ** 2:
                self._fingers[fid] = f"btn:{key}"
                self._press(key)
                return

        # 3. Left third of screen -> floating/anchored joystick
        if px <= config.SCREEN_W * 0.36 and py >= 150:
            self._fingers[fid] = "joy"
            # Anchor near finger if reasonably inside the left zone
            self._joy_center = [
                int(max(_JOY_R + 18, min(config.SCREEN_W * 0.28, px))),
                int(max(220, min(config.SCREEN_H - _JOY_R - 18, py))),
            ]
            self._update_joy(px, py)
            return

        # 4. Tap-World-to-Interact (click on ship/rocket, planet, cave, prompt)
        self._try_world_tap(px, py)

    def _try_world_tap(self, _px: float, _py: float) -> None:
        """Trigger the active contextual world interaction when tapping the world."""
        ctx_key, _lbl, active = self._smart_action()
        if active and ctx_key in (pygame.K_e, pygame.K_l):
            self._tap_key(ctx_key)

    def _on_move(self, fid: int, px: float, py: float) -> None:
        if self._fingers.get(fid) == "joy":
            self._update_joy(px, py)

    def _on_up(self, fid: int) -> None:
        widget = self._fingers.pop(fid, None)
        if widget is None:
            return
        if widget == "joy":
            self._release_joy()
        elif widget.startswith("btn:"):
            key = int(widget.split(":", 1)[1])
            self._release(key)

    # --- virtual key helpers ---
    def _tap_key(self, key: int) -> None:
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0, from_touch=True))
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key, mod=0, unicode="", scancode=0, from_touch=True))

    def _press(self, key: int) -> None:
        if key not in self.held:
            self.held.add(key)
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0, from_touch=True))

    def _release(self, key: int) -> None:
        if key in self.held:
            self.held.discard(key)
            pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key, mod=0, unicode="", scancode=0, from_touch=True))

    # --- joystick ---
    def _update_joy(self, px: float, py: float) -> None:
        jcx, jcy = self._joy_center
        dx = (px - jcx) / _JOY_R
        dy = (py - jcy) / _JOY_R
        mag = math.hypot(dx, dy)
        if mag > 1.0:
            dx /= mag
            dy /= mag

        self._joy_dx = dx
        self._joy_dy = dy

        on_foot = getattr(self.game.scenes.top, "on_foot", False)
        new_held: set[int] = set()
        if dx < -_JOY_DEAD:
            new_held.add(pygame.K_a)
        if dx > _JOY_DEAD:
            new_held.add(pygame.K_d)
        if on_foot:
            if dy < -0.55:
                new_held.add(pygame.K_w)
        else:
            if dy < -_JOY_DEAD:
                new_held.add(pygame.K_w)
            if dy > _JOY_DEAD:
                new_held.add(pygame.K_s)

        joy_keys = {pygame.K_w, pygame.K_s, pygame.K_a, pygame.K_d}
        for k in joy_keys:
            if k in new_held and k not in self.held:
                self._press(k)
            elif k not in new_held and k in self.held:
                any_other = any(w.startswith("btn:") and int(w.split(":")[1]) == k
                                for w in self._fingers.values())
                if not any_other:
                    self._release(k)

    def _release_joy(self) -> None:
        self._joy_dx = 0.0
        self._joy_dy = 0.0
        self._joy_center = [_JOY_CX, _JOY_CY]
        joy_keys = {pygame.K_w, pygame.K_s, pygame.K_a, pygame.K_d}
        for k in joy_keys & self.held:
            any_other = any(w.startswith("btn:") and int(w.split(":")[1]) == k
                            for w in self._fingers.values())
            if not any_other:
                self._release(k)

    # ------------------------------------------------------------------
    # Drawing helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _draw_button(surf: pygame.Surface, x: int, y: int, r: int,
                     label: str, active: bool, highlight: bool = False) -> None:
        alpha = _ALPHA_PRESSED if active else (_ALPHA + 35 if highlight else _ALPHA)
        circle = pygame.Surface((r * 2 + 6, r * 2 + 6), pygame.SRCALPHA)
        if active:
            fill = (255, 210, 100, alpha)
            border = (255, 240, 180, 230)
            tcol = (30, 22, 12)
        elif highlight:
            fill = (40, 120, 140, alpha)
            border = (130, 245, 255, 220)
            tcol = (240, 255, 255)
        else:
            fill = (16, 28, 48, alpha)
            border = (140, 185, 225, 175)
            tcol = (230, 240, 255)
        pygame.draw.circle(circle, fill, (r + 3, r + 3), r)
        pygame.draw.circle(circle, border, (r + 3, r + 3), r, 3)
        surf.blit(circle, (x - r - 3, y - r - 3))
        from .text import text as draw_text
        fsz = 11 if len(label) > 4 else 14
        draw_text(surf, label, (x, y), fsz, tcol, anchor="center", bold=True, outline=not active)

    @staticmethod
    def _draw_pill(surf: pygame.Surface, rect: pygame.Rect, label: str,
                   active: bool, gold: bool = False) -> None:
        box = pygame.Surface(rect.size, pygame.SRCALPHA)
        if active or gold:
            fill = (40, 56, 86, 210) if not active else (255, 210, 100, 210)
            border = (255, 210, 110, 230)
            tcol = (255, 235, 160) if not active else (30, 22, 12)
        else:
            fill = (12, 22, 40, 155)
            border = (120, 165, 210, 165)
            tcol = (220, 235, 250)
        pygame.draw.rect(box, fill, box.get_rect(), border_radius=8)
        pygame.draw.rect(box, border, box.get_rect(), 2, border_radius=8)
        surf.blit(box, rect.topleft)
        from .text import text as draw_text
        draw_text(surf, label, rect.center, 13, tcol, anchor="center", bold=True)

    def _draw_joystick(self, surf: pygame.Surface, pressed: set[int]) -> None:
        jcx, jcy = self._joy_center
        ring = pygame.Surface((_JOY_R * 2 + 8, _JOY_R * 2 + 8), pygame.SRCALPHA)
        pygame.draw.circle(ring, (16, 28, 48, 80), (_JOY_R + 4, _JOY_R + 4), _JOY_R)
        pygame.draw.circle(ring, (150, 190, 230, 130), (_JOY_R + 4, _JOY_R + 4), _JOY_R, 2)
        surf.blit(ring, (jcx - _JOY_R - 4, jcy - _JOY_R - 4))
        nub_x = jcx + int(self._joy_dx * _JOY_R * 0.58)
        nub_y = jcy + int(self._joy_dy * _JOY_R * 0.58)
        nub_r = 30
        nub = pygame.Surface((nub_r * 2 + 4, nub_r * 2 + 4), pygame.SRCALPHA)
        active = bool(pressed & {pygame.K_w, pygame.K_s, pygame.K_a, pygame.K_d})
        col = (255, 215, 110, 200) if active else (160, 200, 235, 145)
        pygame.draw.circle(nub, col, (nub_r + 2, nub_r + 2), nub_r)
        pygame.draw.circle(nub, (235, 245, 255, 210), (nub_r + 2, nub_r + 2), nub_r, 2)
        surf.blit(nub, (nub_x - nub_r - 2, nub_y - nub_r - 2))
