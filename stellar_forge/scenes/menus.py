"""Front-end screens: title, new game, settings, credits, pause, game over.

They all share one look: translucent navy glass panels with gold
selection, cyan secondary text, and the same animated starfield.
"""
from __future__ import annotations

import math
import random

import pygame
from pygame.math import Vector2

from .. import __version__, config
from ..core.game_state import SLOTS, GameState, slot_path
from ..core.scene import Scene
from ..ui.text import bar, panel, text, wrap

GOLD = config.UI_GOLD
CYAN = (140, 210, 255)


def fmt_time(seconds: float) -> str:
    m = int(seconds // 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {int(seconds % 60):02d}s"


def veil(surf, alpha=160):
    v = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    v.fill((0, 2, 10, alpha))
    surf.blit(v, (0, 0))


# -----------------------------------------------------------------------------
MENU_ICONS = {"Continue": "play", "New Game": "plus", "Load Game": "folder", "Logbook": "book",
              "Settings": "gear", "Credits": "star", "Quit": "door", "New Game +": "star", "Resume": "play",
              "Save game": "folder", "Controls": "gear", "Save & quit to title": "door", "Launch": "play",
              "Random seed": "plus", "Back": "door", "Title screen": "door", "New game": "plus",
              "Continue from last save": "play", "Host Co-op": "star", "Join Co-op": "plus",
              "Disconnect": "door", "World settings": "gear", "Hail Survey Corps": "scanner"}


class Menu:
    """Keyboard/mouse menu list. Items are (label, action) or (label, action, hint).

    Console style: plain outlined text with an icon; only the selected item gets a
    gold plate and a lit lamp (see docs/style/ui_title.png)."""

    ROW = 56

    def __init__(self, items: list[tuple], y: int, game, width: int = 360, x: int | None = None, scale: int = 3):
        self.items = items
        self.index = 0
        self.y = y
        self.x = x
        self.game = game
        self.width = width
        self.scale = scale
        self.anim = [0.0] * len(items)

    def rects(self):
        x = (config.SCREEN_W - self.width) // 2 if self.x is None else self.x
        h = 12 * self.scale + 14
        return [pygame.Rect(x, self.y + i * self.ROW, self.width, h) for i in range(len(self.items))]

    def _move(self, d):
        self.index = (self.index + d) % len(self.items)
        self.game.audio.play("ui", 0.5)

    def handle(self, e) -> None:
        if e.type == pygame.KEYDOWN:
            if e.key in (pygame.K_UP, pygame.K_w):
                self._move(-1)
            elif e.key in (pygame.K_DOWN, pygame.K_s):
                self._move(1)
            elif e.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_e, pygame.K_KP_ENTER):
                self.game.audio.play("ui", 0.8)
                self.items[self.index][1]()
        elif e.type == pygame.MOUSEMOTION:
            for i, r in enumerate(self.rects()):
                if r.collidepoint(e.pos) and i != self.index:
                    self.index = i
                    self.game.audio.play("ui", 0.3)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for i, r in enumerate(self.rects()):
                if r.collidepoint(e.pos):
                    self.index = i
                    self.game.audio.play("ui", 0.8)
                    self.items[i][1]()

    def update(self, dt) -> None:
        for i in range(len(self.anim)):
            tgt = 1.0 if i == self.index else 0.0
            self.anim[i] += (tgt - self.anim[i]) * min(1, dt * 14)

    def draw(self, surf, alpha: float = 1.0) -> None:
        from ..ui.text import theme
        th = theme()
        if len(self.anim) != len(self.items):
            self.anim = [0.0] * len(self.items)
        if alpha < 0.05:
            return
        for i, (item, r) in enumerate(zip(self.items, self.rects())):
            label = item[0]
            sel = i == self.index
            nudge = int(self.anim[i] * 4) * 2
            if sel:
                th.plate(surf, r, gold=True)
                th.lamp(surf, (r.x + 20, r.centery))
            ic = th.icons.get(MENU_ICONS.get(label, ""), None)
            x = r.x + 40 + nudge
            if ic is not None:
                surf.blit(ic, ic.get_rect(midleft=(x, r.centery)))
                x += ic.get_width() + 12
            th.text(surf, label, (x, r.centery), self.scale, th.c["accent"] if sel else th.c["text"], "midleft",
                    outline=True)
        if len(self.items[self.index]) > 2 and self.items[self.index][2]:
            last = self.rects()[-1]
            th.text(surf, self.items[self.index][2], (last.x + 40, last.bottom + 12), 2, th.c["dim"], outline=True)


CONTROLS = [
    ("SPACE FLIGHT", ""),
    ("W / S", "Thrust   /   Brake (match speed with nearest body)"),
    ("A D / Arrows", "Rotate      SHIFT  boost (burns fuel)"),
    ("SPACE / mouse", "Fire blaster      Q  switch weapon"),
    ("E  /  L", "Dock (station, gate, Forge)   /   Land on nearby planet"),
    ("M  /  TAB  /  P", "Galaxy map   /   cycle scanner   /   Autopilot"),
    ("V  /  C", "Camera zoom (close, med, far)   /   hail Survey Corps"),
    ("ON FOOT", ""),
    ("A D  /  W", "Walk   /   Jump (hold W in air for jetpack)"),
    ("SPACE / J  |  F / K", "Sword (mine, reflect orbs)   |   Blaster (hold: charged)"),
    ("Q  /  H", "Swap sword & boomerang   /   Use Nano-Medkit"),
    ("E  /  O", "Board ship, caves, NPCs, mine   /   Outpost (at rocket)"),
    ("GENERAL", ""),
    ("B  /  Enter  /  ESC", "Logbook   /   Advance dialogue   /   Pause"),
    ("F11  /  F3", "Fullscreen   /   Toggle FPS"),
    ("GAMEPAD", ""),
    ("Stick / D-pad", "Steer, walk, menus    A fire/confirm    B back    X use"),
    ("Y  LB  RB  LT  RT", "Land   boost   blaster   brake   thrust (View: map)"),
    ("On foot", "A jump    X sword    Y interact    RB blaster    L3: Corps"),
    ("TOUCH SCREEN", ""),
    ("Left stick", "Point where to fly (space)  ·  walk left/right (on foot)"),
    ("Right buttons", "FIRE / BRAKE in space  ·  STRIKE / JUMP / GUN on foot  ·  glowing = do it"),
]


def draw_controls(surf, y0=56) -> None:
    from ..ui.text import theme
    th = theme()
    w = 960
    row_h = 22
    x = (config.SCREEN_W - w) // 2
    th.panel(surf, (x, y0 - 30, w, len(CONTROLS) * row_h + 74))
    for i, (k, v) in enumerate(CONTROLS):
        y = y0 + i * row_h
        if not v:
            th.text(surf, k, (x + 36, y), 2, th.c["accent"])
        else:
            th.text(surf, k, (x + 56, y), 2, (140, 220, 255))
            th.text(surf, v, (x + 310, y), 2, th.c["text"])
    th.text(surf, "press any key or click", (config.SCREEN_W // 2, y0 + len(CONTROLS) * row_h + 12),
            2, th.c["dim"], "midtop")


class ControlsScene(Scene):
    is_overlay = True
    menu = True

    def handle_event(self, e) -> None:
        if e.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            self.game.scenes.pop()

    def draw(self, surf) -> None:
        veil(surf, 210)
        draw_controls(surf)


# -----------------------------------------------------------------------------
class Backdrop:
    """The animated pixel-art space vista shared by the title, credits and menus:
    painted nebula, a big pixel planet with a moon, and the Voyager flying past."""

    def __init__(self, game):
        self.game = game
        self.t = 0.0
        from ..ui.backdrop import pixel_sky
        from ..world.planet_art import render_planet
        self.sky = pixel_sky(w=max(320, (config.SCREEN_W + 3) // 4))
        planet = render_planet(11, None, False, False, biome="forest", size=150)
        self.planet = pygame.transform.scale(planet, (planet.get_width() * 4, planet.get_height() * 4))
        moon = render_planet(4, None, False, False, biome="barren", size=26)
        self.moon = pygame.transform.scale(moon, (moon.get_width() * 4, moon.get_height() * 4))
        a = game.assets
        self.rocket = [a.sprite(p) for p in ("rocket/centreflame.png", "rocket/leftflame.png",
                                             "rocket/rightflame.png")]
        self.raider = a.sprite("alien/alien_ship/alienShip.png")
        self.flyby = None
        self.next_flyby = 2.0
        self.shooting = []
        self.bolts = []
        self.twinkle = [(random.randrange(0, config.SCREEN_W, 4), random.randrange(0, config.SCREEN_H, 4),
                         random.uniform(0, 6)) for _ in range(40)]

    def update(self, dt) -> None:
        self.t += dt
        self.next_flyby -= dt
        if self.flyby is None and self.next_flyby <= 0:
            left = random.random() < 0.5
            y0 = random.uniform(240, 460)
            start = Vector2(-160 if left else config.SCREEN_W + 160, y0)
            end = Vector2(config.SCREEN_W + 200 if left else -200, y0 + random.uniform(-160, 100))
            vel = (end - start).normalize() * random.uniform(260, 330)
            self.flyby = {"pos": start, "vel": vel, "chase": random.random() < 0.5, "t": 0.0, "fire": 0.8}
        if self.flyby:
            f = self.flyby
            f["t"] += dt
            f["pos"] += f["vel"] * dt
            if f["chase"]:
                f["fire"] -= dt
                rp = f["pos"] - f["vel"].normalize() * 220
                if f["fire"] <= 0:
                    f["fire"] = random.uniform(0.4, 0.8)
                    self.bolts.append([Vector2(rp), f["vel"].normalize() * 900, 0.8])
            if not (-500 < f["pos"].x < config.SCREEN_W + 500) or f["t"] > 10:
                self.flyby = None
                self.next_flyby = random.uniform(5, 9)
        for b in self.bolts:
            b[0] += b[1] * dt
            b[2] -= dt
        self.bolts = [b for b in self.bolts if b[2] > 0]
        if random.random() < dt * 0.3:
            p = Vector2(random.uniform(200, config.SCREEN_W), random.uniform(0, 240))
            self.shooting.append([p, Vector2(-1, 0.45).normalize() * random.uniform(600, 900), 0.6])
        for sh in self.shooting:
            sh[0] += sh[1] * dt
            sh[2] -= dt
        self.shooting = [sh for sh in self.shooting if sh[2] > 0]

    def draw(self, surf) -> None:
        surf.blit(self.sky, (0, 0))
        for x, y, ph in self.twinkle:            # twinkling pixel stars
            if math.sin(self.t * 2 + ph) > 0.6:
                surf.fill((255, 250, 230), (x, y, 4, 4))
        for p, v, life in self.shooting:          # shooting stars as stepped pixel trails
            d = v.normalize()
            for k in range(6):
                q = p - d * k * 12
                c = 255 - k * 35
                surf.fill((c, c, min(255, c + 20)), (int(q.x) // 4 * 4, int(q.y) // 4 * 4, 4, 4))
        ang = self.t * 0.12
        moon_pos = (config.SCREEN_W - 200 + math.cos(ang) * 30, 130 + math.sin(ang) * 10)
        surf.blit(self.moon, self.moon.get_rect(center=moon_pos))
        surf.blit(self.planet, (config.SCREEN_W - 470, config.SCREEN_H - 300))
        for b in self.bolts:
            d = b[1].normalize()
            for k in range(4):
                q = b[0] - d * k * 8
                surf.fill((130, 255, 120), (int(q.x) // 2 * 2, int(q.y) // 2 * 2, 6, 6))
        if self.flyby:
            f = self.flyby
            heading = math.degrees(math.atan2(f["vel"].x, -f["vel"].y))
            img = pygame.transform.rotate(self.rocket[int(self.t * 12) % 3], -heading)
            surf.blit(img, img.get_rect(center=f["pos"]))
            if f["chase"]:
                rp = f["pos"] - f["vel"].normalize() * 220
                r2 = pygame.transform.rotate(self.raider, -heading)
                surf.blit(r2, r2.get_rect(center=rp))


# -----------------------------------------------------------------------------
class TitleScene(Scene):
    menu = True
    music = "title"

    def __init__(self, game):
        super().__init__(game)
        self.backdrop = Backdrop(game)
        a = game.assets
        if a.exists("generated/ui/logo_1x.png"):        # the painted logo, at a whole-number scale
            art = a.image("generated/ui/logo_1x.png")
            self.logo = pygame.transform.scale(art, (art.get_width() * 2, art.get_height() * 2))
            self.logo_has_subtitle = True
        else:
            from ..ui.backdrop import logo
            self.logo = logo("STELLAR FORGE", 9)
            self.logo_has_subtitle = False
        self.t = 0.0
        self._find_latest()
        self._build_menu()

    def _find_latest(self):
        """Continue = the most recently played slot."""
        paths = [p for p in [slot_path(i) for i in range(SLOTS)] if p.exists()]
        if (config.SAVE_FILE.exists() and config.SAVE_FILE not in paths
                and not config.SAVE_FILE.name.startswith("coop_")):
            paths.append(config.SAVE_FILE)
        self.latest = max(paths, key=lambda p: p.stat().st_mtime) if paths else None
        self.save = GameState.load(self.latest) if self.latest else None

    def _build_menu(self):
        items = []
        if self.save:
            items.append(("Continue", self._continue, "Pick a world to continue"))
        items.append(("New Game", self._new, "Start a fresh galaxy in any of 3 slots"))
        if self.save and self.save.forge_restored:
            items.append(("New Game +", self._ng_plus, "New galaxy, harder foes, keep your gear"))
        items += [("Logbook", self._logbook, "Achievements, codex and stats"),
                  ("Host Co-op", self._host, "Pick one of your 3 worlds and open it to friends"),
                  ("Join Co-op", self._join, "Join a friend's co-op game"),
                  ("Settings", self._settings, "Audio, display, controls and touch"),
                  ("Credits", self._credits, ""),
                  ("Quit", self._quit, "")]
        self.menu = Menu(items, 262, self.game, 340, x=88)
        self.menu.ROW = 52 if len(items) <= 7 else (46 if len(items) == 8 else 43)

    def on_canvas_resize(self) -> None:
        self.backdrop = Backdrop(self.game)       # repaint the vista at the phone's real width

    def on_enter(self) -> None:
        self.game.dialogue.queue.clear()
        self.game.dialogue.on_done.clear()
        self.game.banner.t = 0.0
        self.game.toasts.items.clear()
        self.game.audio.loop("thrust", False)

    def on_resume(self) -> None:
        self._find_latest()
        idx = self.menu.index
        self._build_menu()
        self.menu.index = min(idx, len(self.menu.items) - 1)

    def _continue(self):
        """Choose which world to continue; the one played most recently is already selected."""
        latest = next((i for i in range(SLOTS) if slot_path(i) == self.latest), None)
        if latest is None and self.latest:              # an old save outside the three slots
            self.game.select_save(self.latest)
            if not self.game.continue_game():
                self.game.toasts.add("Save file could not be read", config.UI_DANGER)
            return
        self.game.scenes.push(SlotScene(self.game, "load", index=latest))

    def _new(self):
        self.game.scenes.push(SlotScene(self.game, "new"))

    def _ng_plus(self):
        if self.latest:
            self.game.select_save(self.latest)
        self.game.new_game_plus()

    def _logbook(self):
        from .logbook import LogbookScene
        self.game.scenes.push(LogbookScene(self.game, state=self.save or GameState()))

    def _settings(self):
        self.game.scenes.push(SettingsScene(self.game))

    def _help(self):
        self.game.scenes.push(ControlsScene(self.game))

    def _credits(self):
        self.game.scenes.push(CreditsScene(self.game))

    def _host(self):
        self.game.scenes.push(SlotScene(self.game, "host"))

    def _join(self):
        self.game.scenes.push(JoinScene(self.game))

    def _quit(self):
        self.game.running = False

    def handle_event(self, e) -> None:
        if self.t < 0.6:
            if e.type == pygame.KEYDOWN:
                self.t = 1.6  # skip the intro
            return
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            self.menu.index = len(self.menu.items) - 1
            return
        self.menu.handle(e)

    def update(self, dt) -> None:
        self.t += dt
        self.backdrop.update(dt)
        self.menu.update(dt)

    def draw(self, surf) -> None:
        from ..ui.text import theme
        th = theme()
        self.backdrop.draw(surf)
        k = max(0.0, min(1.0, self.t / 1.2))
        ease = 1 - (1 - k) ** 3
        y = int(-60 + ease * (72 if self.logo_has_subtitle else 106)) // 2 * 2
        logo = self.logo
        if k < 1:
            logo = logo.copy()
            logo.set_alpha(int(255 * k))
        surf.blit(logo, logo.get_rect(midtop=(config.SCREEN_W // 2, y)))
        if not self.logo_has_subtitle:
            th.text(surf, "·  THE  LAST  VOYAGER  ·", (config.SCREEN_W // 2, y + 150), 3, (130, 220, 255), "midtop",
                    outline=True)
        m = max(0.0, min(1.0, (self.t - 0.8) / 0.5))
        if m > 0:
            self.menu.draw(surf, m)
            if self.save and self.menu.items[self.menu.index][0] in ("Continue", "New Game +", "Logbook"):
                self._save_card(surf, m)
        th.text(surf, f"v{__version__}", (config.SCREEN_W - 16, config.SCREEN_H - 14), 2, (120, 130, 160),
                "bottomright", outline=True)
        if not self.game.touch.enabled:
            th.text(surf, "↑↓ choose   Enter select   F11 fullscreen", (16, config.SCREEN_H - 14), 2, (120, 130, 160),
                    "bottomleft", outline=True)

    def _save_card(self, surf, alpha) -> None:
        """A small card beside Continue: chapter, Keys/Shards, credits, play time."""
        from ..systems.quests import CHAPTERS
        from ..ui.text import theme
        th = theme()
        st = self.save
        r0 = self.menu.rects()[self.menu.index]
        card = th.plate(surf, (r0.right + 20, r0.y - 8, 420, 104))
        ch = CHAPTERS[min(st.chapter, len(CHAPTERS) - 1)]
        th.text(surf, f"Ch.{st.chapter + 1} · {ch['title']}", (card.x + 20, card.y + 18), 2, th.c["accent"])
        x = th.counter(surf, (card.x + 20, card.y + 62), "key", f"{len(st.relics)}/3").right + 18
        if st.boss_defeated:
            x = th.counter(surf, (x, card.y + 62), "shard", f"{len(st.shards)}/5").right + 18
        th.counter(surf, (x, card.y + 62), "coin", f"{st.credits:,}", th.c["accent"])
        th.text(surf, fmt_time(st.play_time) + (f" · NG+{st.ng_plus}" if st.ng_plus else ""),
                (card.right - 20, card.y + 18), 2, th.c["dim"], "topright")


def _keyboard(on: bool, rect: pygame.Rect | None = None) -> None:
    """Show / hide the phone's on-screen keyboard (desktop text input is always on)."""
    if not config.IS_ANDROID:
        return
    try:
        if on:
            if rect is not None:
                pygame.key.set_text_input_rect(rect)
            pygame.key.start_text_input()
        else:
            pygame.key.stop_text_input()
    except (pygame.error, AttributeError):
        pass


def _world_summary(world: dict) -> str:
    from ..systems import world_settings as ws
    return (f"Enemies {ws.label(world, 'enemies')}  ·  Fuel {ws.label(world, 'fuel')}  ·  "
            f"Income {ws.label(world, 'rewards')}  ·  {ws.label(world, 'max_players')} players")


class NewGameScene(Scene):
    """Create a world: name it, pick a seed, difficulty and world settings."""
    is_overlay = True
    menu = True

    DIFFS = ["story", "normal", "hard"]
    FIELDS = ("name", "seed")

    def __init__(self, game, overwrite: bool, slot: int | None = None, on_created=None):
        super().__init__(game)
        from ..systems import world_settings
        self.overwrite = overwrite
        self.slot = slot
        self.on_created = on_created          # host flow: called after the world exists
        self.name = ""
        self.seed = str(random.randint(1, 999_999))
        self.diff = "normal"
        self.world = world_settings.defaults()
        self.error = ""
        # on a phone the keyboard only opens when the name box is tapped
        self.focus = "menu" if config.IS_ANDROID else "name"
        self.panel = pygame.Rect((config.SCREEN_W - 600) // 2, 84, 600, 612)
        self.menu = Menu([("Launch", self._launch), ("Difficulty", self._cycle_diff),
                          ("World settings", self._world_settings), ("Random seed", self._reroll),
                          ("Back", self._back)], self.panel.y + 262, game, 340)
        self.menu.ROW = 44

    # --- layout -----------------------------------------------------------
    def _box(self, field: str) -> pygame.Rect:
        r = self.panel
        y = r.y + 92 if field == "name" else r.y + 176
        return pygame.Rect(r.centerx - 200, y, 400, 46)

    # --- focus ------------------------------------------------------------
    def _set_focus(self, f: str) -> None:
        if f == self.focus:
            return
        self.focus = f
        _keyboard(f in self.FIELDS, self._box(f) if f in self.FIELDS else None)
        self.game.audio.play("ui", 0.3)

    def on_enter(self) -> None:
        if self.focus in self.FIELDS:
            _keyboard(True, self._box(self.focus))

    def on_pause(self) -> None:
        _keyboard(False)

    def on_resume(self) -> None:
        if self.focus in self.FIELDS:
            _keyboard(True, self._box(self.focus))

    def on_exit(self) -> None:
        _keyboard(False)

    # --- actions ------------------------------------------------------------
    def _cycle_diff(self, d=1):
        i = self.DIFFS.index(self.diff)
        self.diff = self.DIFFS[(i + d) % 3]

    def _world_settings(self):
        self.game.scenes.push(WorldSettingsScene(self.game, self.world, creating=True))

    def _launch(self):
        from ..systems import world_settings
        name = world_settings.clean_name(self.name)
        if not name:
            self.error = "Give your world a name first"
            self.game.audio.play("deny")
            self.focus = "menu"
            self._set_focus("name")
            return
        try:
            seed = int(self.seed) if self.seed else random.randint(1, 999_999)
        except ValueError:
            seed = random.randint(1, 999_999)
        if self.slot is not None:
            self.game.select_save(slot_path(self.slot))
            self.game.settings.last_slot = self.slot
        _keyboard(False)
        self.game.new_game(seed=seed, difficulty=self.diff, switch_scene=False, name=name, world=self.world)
        if self.on_created is not None:
            self.on_created()
        else:                                   # a brand-new world opens with the cinematic
            from .intro import IntroScene
            self.game.scenes.switch(IntroScene(self.game, on_done=self.game.enter_world))

    def _reroll(self):
        self.seed = str(random.randint(1, 999_999))

    def _back(self):
        self.game.scenes.pop()

    # --- input --------------------------------------------------------------
    def handle_event(self, e) -> None:
        from ..systems import world_settings
        if e.type == pygame.TEXTINPUT and self.focus in self.FIELDS:
            if self.focus == "name":
                for ch in e.text:
                    if ch.isprintable() and len(self.name) < world_settings.NAME_MAX:
                        self.name += ch
                        self.error = ""
            else:
                for ch in e.text:
                    if ch.isdigit() and len(self.seed) < 9:
                        self.seed += ch
            self.game.audio.play("ui", 0.2)
            return
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                if self.focus in self.FIELDS and config.IS_ANDROID:
                    self._set_focus("menu")       # first Back just closes the keyboard
                else:
                    self._back()
                return
            order = ["name", "seed", "menu"]
            if self.focus in self.FIELDS:
                if e.key == pygame.K_BACKSPACE:
                    if self.focus == "name":
                        self.name = self.name[:-1]
                    else:
                        self.seed = self.seed[:-1]
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB, pygame.K_DOWN):
                    if e.key == pygame.K_TAB and e.mod & pygame.KMOD_SHIFT:
                        self._set_focus(order[(order.index(self.focus) - 1) % 3])
                    else:
                        self._set_focus(order[order.index(self.focus) + 1])
                        if self.focus == "menu":
                            self.menu.index = 0
                elif e.key == pygame.K_UP and self.focus == "seed":
                    self._set_focus("name")
                return                            # typed letters never drive the menu
            if e.key == pygame.K_TAB:
                self._set_focus("name")
                return
            if e.key == pygame.K_UP and self.menu.index == 0:
                self._set_focus("seed")
                return
            if e.key in (pygame.K_LEFT, pygame.K_RIGHT) and self.menu.index == 1:
                self._cycle_diff(1 if e.key == pygame.K_RIGHT else -1)
                self.game.audio.play("ui", 0.5)
                return
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for f in self.FIELDS:
                if self._box(f).inflate(0, 16).collidepoint(e.pos):
                    self.focus = "menu"           # force the keyboard to (re)open on tap
                    self._set_focus(f)
                    return
            if any(r.collidepoint(e.pos) for r in self.menu.rects()):
                self._set_focus("menu")
        self.menu.handle(e)

    def update(self, dt) -> None:
        self.menu.update(dt)

    # --- draw -----------------------------------------------------------------
    def _field(self, surf, field: str, label: str, value: str, placeholder: str) -> None:
        box = self._box(field)
        focused = self.focus == field
        text(surf, label, (box.x, box.y - 6), 13, GOLD if focused else CYAN, bold=True, anchor="bottomleft")
        panel(surf, box, color=(4, 8, 20, 255), border=GOLD if focused else (70, 90, 130), radius=6)
        cursor = "_" if focused and int(pygame.time.get_ticks() / 400) % 2 else ""
        if value:
            text(surf, value + cursor, (box.x + 16, box.centery), 22, (255, 255, 255), bold=True, anchor="midleft")
        else:
            text(surf, placeholder + cursor, (box.x + 16, box.centery), 18, (120, 130, 160), anchor="midleft")

    def draw(self, surf) -> None:
        veil(surf, 210)
        from ..systems.items import DIFFICULTY
        self.menu.items[1] = (f"Difficulty: {DIFFICULTY[self.diff]['name']}", self._cycle_diff,
                              DIFFICULTY[self.diff]["desc"])
        self.menu.items[2] = ("World settings", self._world_settings, _world_summary(self.world))
        r = self.panel
        panel(surf, r, color=(8, 14, 30, 240), border=GOLD)
        text(surf, "NEW WORLD" + (f"  ·  SLOT {self.slot + 1}" if self.slot is not None else ""),
             (r.centerx, r.y + 18), 26, GOLD, bold=True, anchor="midtop")
        tap = "tap" if config.IS_ANDROID else "type"
        self._field(surf, "name", "WORLD NAME", self.name, f"{tap} to name your world")
        self._field(surf, "seed", "SEED  (every seed is a different galaxy)", self.seed, f"{tap} digits")
        y = self._box("seed").bottom + 12
        if self.error:
            text(surf, self.error, (r.centerx, y), 14, config.UI_DANGER, bold=True, anchor="midtop")
        elif self.overwrite:
            text(surf, "Warning: this replaces the world in this slot.", (r.centerx, y), 14,
                 config.UI_WARN, bold=True, anchor="midtop")
        self.menu.draw(surf)


class WorldSettingsScene(Scene):
    """World rules. While creating every option is open; later the starting ones are locked."""
    is_overlay = True
    menu = True

    def __init__(self, game, world: dict, creating: bool, title: str = ""):
        super().__init__(game)
        self.world = world
        self.creating = creating
        self.title = title
        self.index = 0
        self.frame = pygame.Rect((config.SCREEN_W - 680) // 2, 110, 680, 520)

    def _rows(self) -> list[str]:
        from ..systems.world_settings import OPTIONS
        return [k for k, o in OPTIONS.items() if self.creating or o[3]] + ["back"]

    def _rects(self) -> list[pygame.Rect]:
        f = self.frame
        return [pygame.Rect(f.x + 40, f.y + 96 + i * 62, f.w - 80, 52) for i in range(len(self._rows()))]

    def _activate(self, d: int = 1) -> None:
        from ..systems import world_settings
        row = self._rows()[self.index]
        if row == "back":
            self._close()
            return
        world_settings.cycle(self.world, row, d)
        self.game.audio.play("ui", 0.5)

    def _close(self) -> None:
        if not self.creating:
            net = self.game.net
            if net is not None and net.is_host and hasattr(net.transport, "max_players"):
                net.transport.max_players = self.game._max_players()
            self.game.save()
            self.game.toasts.add("World settings saved", config.UI_GOOD, 2.0)
        self.game.scenes.pop()

    def handle_event(self, e) -> None:
        rows = self._rows()
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self._close()
            elif e.key in (pygame.K_UP, pygame.K_w):
                self.index = (self.index - 1) % len(rows)
                self.game.audio.play("ui", 0.4)
            elif e.key in (pygame.K_DOWN, pygame.K_s):
                self.index = (self.index + 1) % len(rows)
                self.game.audio.play("ui", 0.4)
            elif e.key in (pygame.K_LEFT, pygame.K_a):
                if rows[self.index] != "back":
                    self._activate(-1)
            elif e.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self._activate(1)
        elif e.type == pygame.MOUSEMOTION:
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self.index = i
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self.index = i
                    # tap the left third to step back, anywhere else to step forward
                    self._activate(-1 if e.pos[0] < r.x + r.w // 3 and rows[i] != "back" else 1)

    def draw(self, surf) -> None:
        from ..systems import world_settings as ws
        veil(surf, 215)
        f = self.frame
        panel(surf, f, color=(8, 14, 30, 245), border=GOLD)
        text(surf, "WORLD SETTINGS", (f.centerx, f.y + 18), 26, GOLD, bold=True, anchor="midtop")
        if self.title:
            text(surf, self.title, (f.centerx, f.y + 56), 15, CYAN, anchor="midtop")
        rows = self._rows()
        for i, (row, r) in enumerate(zip(rows, self._rects())):
            sel = i == self.index
            panel(surf, r, color=(24, 44, 76, 235) if sel else (10, 18, 36, 220),
                  border=GOLD if sel else (60, 80, 120), radius=6, corners=False)
            if row == "back":
                text(surf, "Done", r.center, 18, (255, 235, 190) if sel else (210, 220, 240), bold=True,
                     anchor="center")
                continue
            text(surf, ws.OPTIONS[row][0], (r.x + 18, r.centery), 18, (255, 235, 190) if sel else (210, 220, 240),
                 anchor="midleft")
            text(surf, f"<  {ws.label(self.world, row)}  >", (r.right - 18, r.centery), 18, CYAN, bold=True,
                 anchor="midright")
        row = rows[self.index]
        desc = ws.OPTIONS[row][2] if row != "back" else ""
        if desc:
            text(surf, desc, (f.centerx, f.bottom - 56), 14, (190, 205, 230), anchor="midtop")
        if not self.creating:
            text(surf, "Starting credits can only be chosen when a world is created.", (f.centerx, f.bottom - 30),
                 12, (140, 150, 180), anchor="midtop")


class SlotScene(Scene):
    """Three save slots: pick one to start a new game in, or to load."""
    is_overlay = True
    menu = True

    def __init__(self, game, mode: str, index: int | None = None):
        super().__init__(game)
        self.mode = mode
        self.index = min(game.settings.last_slot if index is None else index, SLOTS - 1)
        self.saves = [GameState.load(slot_path(i)) if slot_path(i).exists() else None for i in range(SLOTS)]

    def _rects(self):
        w = 340
        x0 = (config.SCREEN_W - (w * 3 + 40)) // 2
        return [pygame.Rect(x0 + i * (w + 20), 290, w, 260) for i in range(SLOTS)]

    def _pick(self, i):
        st = self.saves[i]
        if self.mode == "host":
            self.game.settings.last_slot = i
            self.game.select_save(slot_path(i))
            if st is not None:
                if not self.game.continue_game(switch_scene=False):
                    self.game.audio.play("deny")
                    self.game.toasts.add("That world could not be read", config.UI_DANGER)
                    return
                self.game.scenes.push(HostScene(self.game, slot=i))
            else:
                g = self.game
                self.game.scenes.pop()
                def to_host():
                    from .intro import IntroScene

                    def after():
                        g.scenes.switch(TitleScene(g))
                        g.scenes.push(HostScene(g, slot=i), force=True)
                    g.scenes.switch(IntroScene(g, on_done=after))
                self.game.scenes.push(NewGameScene(g, overwrite=False, slot=i, on_created=to_host))
            return
        if self.mode == "load":
            if st is None:
                self.game.audio.play("deny")
                return
            self.game.settings.last_slot = i
            self.game.select_save(slot_path(i))
            self.game.continue_game()
        else:
            self.game.scenes.pop()
            self.game.scenes.push(NewGameScene(self.game, overwrite=st is not None, slot=i))

    def handle_event(self, e) -> None:
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self.game.scenes.pop()
            elif e.key in (pygame.K_LEFT, pygame.K_a):
                self.index = (self.index - 1) % SLOTS
                self.game.audio.play("ui", 0.4)
            elif e.key in (pygame.K_RIGHT, pygame.K_d):
                self.index = (self.index + 1) % SLOTS
                self.game.audio.play("ui", 0.4)
            elif e.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_e):
                self._pick(self.index)
        elif e.type == pygame.MOUSEMOTION:
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self.index = i
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self._pick(i)

    def draw(self, surf) -> None:
        from ..systems.quests import CHAPTERS
        veil(surf, 225)
        title = {"new": "CHOOSE A SLOT", "load": "CONTINUE  ·  CHOOSE A WORLD",
                 "host": "HOST CO-OP  ·  CHOOSE A WORLD"}[self.mode]
        text(surf, title, (config.SCREEN_W // 2, 245), 30, GOLD, bold=True, anchor="center")
        for i, (r, st) in enumerate(zip(self._rects(), self.saves)):
            sel = i == self.index
            panel(surf, r, color=(16, 30, 56, 240) if sel else (8, 14, 30, 220), border=GOLD if sel else CYAN,
                  corners=sel)
            text(surf, f"SLOT {i + 1}", (r.x + 18, r.y + 16), 14, CYAN, bold=True)
            if st is None:
                text(surf, "Empty", (r.centerx, r.centery), 22, (150, 160, 185), anchor="center")
                hint = {"new": "Start a new voyage here", "host": "Create a new world to host", "load": ""}
                text(surf, hint[self.mode], (r.centerx, r.centery + 30), 13, (130, 140, 165), anchor="center")
                continue
            ch = CHAPTERS[min(st.chapter, len(CHAPTERS) - 1)]
            text(surf, st.world_name or ch["title"], (r.x + 18, r.y + 46), 20, (255, 235, 190),
                 bold=True)
            rows = [f"Chapter {st.chapter + 1}  ·  {st.diff['name']}", f"Keys {len(st.relics)}/3  ·  "
                    f"Shards {len(st.shards)}/5", f"{st.credits:,} credits", f"{len(st.landed_planets)} worlds walked",
                    f"Played {fmt_time(st.play_time)}" + (f"  ·  NG+{st.ng_plus}" if st.ng_plus else ""),
                    f"Seed {st.seed}"]
            for j, line in enumerate(rows):
                text(surf, line, (r.x + 18, r.y + 82 + j * 26), 14, (200, 212, 232))
            if self.mode == "new":
                text(surf, "will be overwritten", (r.right - 18, r.y + 16), 12, config.UI_WARN, anchor="topright")
            elif self.mode == "host":
                text(surf, "host this world", (r.right - 18, r.y + 16), 12, config.UI_GOOD, anchor="topright")
        text(surf, "Left/Right choose  ·  Enter select  ·  Esc back", (config.SCREEN_W // 2, 570), 13,
             (140, 150, 180), anchor="midtop")


class KeybindScene(Scene):
    """Rebind any action. Enter, then press the new key."""
    is_overlay = True
    menu = True

    def __init__(self, game):
        super().__init__(game)
        self.index = 0
        self.waiting = False

    def _rows(self):
        from ..core.input import ACTIONS
        return list(ACTIONS) + [("reset", "Reset all to defaults", None), ("back", "Back", None)]

    def handle_event(self, e) -> None:
        from ..core.input import ACTION_DEFAULT
        rows = self._rows()
        if e.type != pygame.KEYDOWN:
            return
        s = self.game.settings
        if self.waiting:
            self.waiting = False
            if e.key == pygame.K_ESCAPE:
                return
            action = rows[self.index][0]
            binds = dict(s.bindings)
            old = binds.get(action, ACTION_DEFAULT[action])
            for a in ACTION_DEFAULT:   # swap with whoever had that key
                if binds.get(a, ACTION_DEFAULT[a]) == e.key and a != action:
                    binds[a] = old
            binds[action] = e.key
            s.bindings = {a: k for a, k in binds.items() if k != ACTION_DEFAULT[a]}
            self.game.input.rebuild_bindings()
            self.game.audio.play("relic", 0.4)
            return
        if e.key == pygame.K_ESCAPE:
            s.save()
            self.game.scenes.pop()
        elif e.key in (pygame.K_UP,):
            self.index = (self.index - 1) % len(rows)
        elif e.key in (pygame.K_DOWN,):
            self.index = (self.index + 1) % len(rows)
        elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            key = rows[self.index][0]
            if key == "back":
                s.save()
                self.game.scenes.pop()
            elif key == "reset":
                s.bindings = {}
                self.game.input.rebuild_bindings()
                self.game.toasts.add("Controls reset to defaults", config.UI_GOOD)
            else:
                self.waiting = True
                self.game.audio.play("ui", 0.6)

    def draw(self, surf) -> None:
        veil(surf, 210)
        rows = self._rows()
        f = pygame.Rect((config.SCREEN_W - 720) // 2, 40, 720, 640)
        panel(surf, f, color=(8, 14, 30, 245), border=GOLD)
        text(surf, "CONTROLS", (f.centerx, f.y + 14), 24, GOLD, bold=True, anchor="midtop")
        for i, (aid, label, _d) in enumerate(rows):
            y = f.y + 56 + i * 31
            sel = i == self.index
            r = pygame.Rect(f.x + 30, y, f.w - 60, 28)
            if sel:
                panel(surf, r, color=(24, 44, 76, 230), border=GOLD, radius=5, corners=False)
            text(surf, label, (r.x + 12, r.centery), 15, (255, 235, 190) if sel else (210, 220, 240), anchor="midleft")
            if aid not in ("reset", "back"):
                name = "press a key..." if (sel and self.waiting) else self.game.input.key_name(aid)
                text(surf, name, (r.right - 12, r.centery), 15, CYAN if not self.waiting or not sel else
                     config.UI_WARN, bold=True, anchor="midright")
        text(surf, "Up/Down choose  ·  Enter rebind  ·  Esc back", (f.centerx, f.bottom - 14), 12, (140, 150, 180),
             anchor="midbottom")


# -----------------------------------------------------------------------------
class SettingsScene(Scene):
    is_overlay = True
    menu = True

    SHAKE = [(0.0, "Off"), (0.5, "Reduced"), (1.0, "Full")]

    def __init__(self, game):
        super().__init__(game)
        self.index = 0

    def rows(self):
        s = self.game.settings
        shake = min(self.SHAKE, key=lambda x: abs(x[0] - s.shake))[1]
        rows = [
            ("Master volume", "slider", "master"),
            ("Music", "slider", "music"),
            ("Sound effects", "slider", "sfx"),
            ("Screen shake", shake, "shake"),
        ]
        if config.IS_ANDROID:                      # a phone: no window, no keyboard
            rows += [("Show FPS", "On" if s.show_fps else "Off", "show_fps"),
                     ("Colour-blind signals", "On" if s.colorblind else "Off", "colorblind"),
                     ("Touch controls...", "", "touch")]
        else:                                      # PC: no touch options at all
            rows += [("Fullscreen", "On" if s.fullscreen else "Off", "fullscreen"),
                     ("Control hints", "On" if s.show_hints else "Off", "show_hints"),
                     ("Show FPS", "On" if s.show_fps else "Off", "show_fps"),
                     ("Colour-blind signals", "On" if s.colorblind else "Off", "colorblind"),
                     ("Rebind controls...", "", "keys"), ("Controls reference", "", "ref")]
        return rows + [("Back", "", "back")]

    def _change(self, key: str, d: int) -> None:
        s = self.game.settings
        if key in ("master", "music", "sfx"):
            setattr(s, key, round(max(0.0, min(1.0, getattr(s, key) + 0.1 * d)), 2))
        elif key == "shake":
            vals = [v for v, _ in self.SHAKE]
            i = min(range(3), key=lambda k: abs(vals[k] - s.shake))
            s.shake = vals[(i + d) % 3]
        elif key == "fullscreen":
            self.game.toggle_fullscreen()
        elif key in ("show_hints", "show_fps", "colorblind"):
            setattr(s, key, not getattr(s, key))
        elif key == "keys":
            self.game.scenes.push(KeybindScene(self.game))
            return
        elif key == "touch":
            self.game.scenes.push(TouchSettingsScene(self.game))
            return
        elif key == "ref":
            self.game.scenes.push(ControlsScene(self.game))
            return
        elif key == "back":
            self._close()
            return
        self.game.apply_settings()
        self.game.audio.play("ui", 0.7)

    def _close(self):
        self.game.settings.save()
        self.game.scenes.pop()

    def _rects(self):
        r = self._frame()
        n = len(self.rows())
        pitch = min(54, (r.h - 100) // n)                  # roomier rows when there are fewer (phones)
        return [pygame.Rect(r.x + 30, r.y + 62 + i * pitch, r.w - 60, pitch - 6) for i in range(n)]

    def _frame(self):
        return pygame.Rect((config.SCREEN_W - 620) // 2, 42, 620, 636)

    def handle_event(self, e) -> None:
        rows = self.rows()
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self._close()
            elif e.key in (pygame.K_UP, pygame.K_w):
                self.index = (self.index - 1) % len(rows)
                self.game.audio.play("ui", 0.4)
            elif e.key in (pygame.K_DOWN, pygame.K_s):
                self.index = (self.index + 1) % len(rows)
                self.game.audio.play("ui", 0.4)
            elif e.key in (pygame.K_LEFT, pygame.K_a):
                self._change(rows[self.index][2], -1)
            elif e.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_RETURN, pygame.K_SPACE):
                self._change(rows[self.index][2], 1)
        elif e.type == pygame.MOUSEMOTION:
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self.index = i
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 3):
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self.index = i
                    key = rows[i][2]
                    if rows[i][1] == "slider":
                        frac = (e.pos[0] - (r.right - 250)) / 230
                        if 0 <= frac <= 1.05:
                            setattr(self.game.settings, key, round(min(1.0, frac) * 10) / 10)
                            self.game.apply_settings()
                            return
                    self._change(key, 1 if e.button == 1 else -1)

    def draw(self, surf) -> None:
        veil(surf, 210)
        f = self._frame()
        panel(surf, f, color=(8, 14, 30, 240), border=GOLD)
        text(surf, "SETTINGS", (f.centerx, f.y + 22), 26, GOLD, bold=True, anchor="midtop")
        s = self.game.settings
        for i, ((label, val, key), r) in enumerate(zip(self.rows(), self._rects())):
            sel = i == self.index
            panel(surf, r, color=(24, 44, 76, 230) if sel else (10, 18, 32, 200),
                  border=GOLD if sel else (50, 70, 100), radius=6, corners=sel)
            if key in ("back", "keys", "ref", "touch"):
                text(surf, label, r.center, 17, (255, 235, 190) if sel else (210, 220, 240), bold=sel, anchor="center")
                continue
            text(surf, label, (r.x + 16, r.centery), 17, (255, 235, 190) if sel else (210, 220, 240), bold=sel,
                 anchor="midleft")
            if val == "slider":
                v = getattr(s, key)
                bar(surf, (r.right - 250, r.centery - 8, 230, 16), v, (120, 200, 255) if sel else (90, 150, 210))
                text(surf, f"{int(v * 100)}%", (r.right - 260, r.centery), 15, (200, 215, 240), anchor="midright")
            else:
                text(surf, f"<  {val}  >" if sel else val, (r.right - 20, r.centery), 17,
                     CYAN if sel else (190, 205, 230), bold=True, anchor="midright")
        hint = "tap a row to change it" if self.game.touch.active else "Up/Down choose  ·  Left/Right change  ·  Esc back"
        text(surf, hint, (f.centerx, f.bottom - 18), 13, (140, 150, 180), anchor="midbottom")


class TouchSettingsScene(Scene):
    """Phone controls: button size and opacity, left-handed layout, stick, steering, haptics."""
    is_overlay = True
    menu = True

    OPTIONS = [
        ("touch_size", "Button size", [(0.85, "Small"), (1.0, "Medium"), (1.15, "Large")],
         "How big the on-screen buttons are."),
        ("touch_opacity", "Button opacity", [(0.4, "Low"), (0.6, "Medium"), (0.8, "High")],
         "How solid the buttons look when you're not pressing them."),
        ("touch_left_handed", "Layout", [(False, "Right-handed"), (True, "Left-handed")],
         "Left-handed puts the buttons on the left and the stick on the right."),
        ("touch_float_stick", "Stick", [(True, "Floating"), (False, "Fixed")],
         "Floating: the stick appears wherever your thumb lands. Fixed: always in the corner."),
        ("touch_steer", "Space steering", [("direction", "Point to fly"), ("classic", "Classic")],
         "Point to fly: the ship turns where you point and thrusts. Classic: left/right turn, up thrusts."),
        ("haptics", "Vibration", [(True, "On"), (False, "Off")],
         "Short vibrations when you press buttons and take hits."),
    ]

    def __init__(self, game):
        super().__init__(game)
        self.index = 0
        self.frame = pygame.Rect((config.SCREEN_W - 660) // 2, 80, 660, 560)

    def _rows(self):
        return [o[0] for o in self.OPTIONS] + ["back"]

    def _rects(self):
        f = self.frame
        return [pygame.Rect(f.x + 30, f.y + 70 + i * 60, f.w - 60, 52) for i in range(len(self._rows()))]

    def _label(self, key) -> str:
        opt = next(o for o in self.OPTIONS if o[0] == key)
        cur = getattr(self.game.settings, key)
        return min(opt[2], key=lambda c: abs(c[0] - cur) if isinstance(cur, float) else (c[0] != cur))[1]

    def _cycle(self, key, d=1) -> None:
        opt = next(o for o in self.OPTIONS if o[0] == key)
        vals = [c[0] for c in opt[2]]
        cur = getattr(self.game.settings, key)
        i = min(range(len(vals)), key=lambda k: abs(vals[k] - cur) if isinstance(cur, float) else (vals[k] != cur))
        setattr(self.game.settings, key, vals[(i + d) % len(vals)])
        self.game.apply_settings()
        self.game.audio.play("ui", 0.6)
        if key == "haptics" and self.game.settings.haptics:
            self.game.haptic(25)

    def _close(self):
        self.game.settings.save()
        self.game.scenes.pop()

    def handle_event(self, e) -> None:
        rows = self._rows()
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self._close()
            elif e.key in (pygame.K_UP, pygame.K_w):
                self.index = (self.index - 1) % len(rows)
            elif e.key in (pygame.K_DOWN, pygame.K_s):
                self.index = (self.index + 1) % len(rows)
            elif e.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_a, pygame.K_d, pygame.K_RETURN, pygame.K_SPACE):
                if rows[self.index] == "back":
                    self._close()
                else:
                    self._cycle(rows[self.index], -1 if e.key in (pygame.K_LEFT, pygame.K_a) else 1)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for i, r in enumerate(self._rects()):
                if r.collidepoint(e.pos):
                    self.index = i
                    if rows[i] == "back":
                        self._close()
                    else:
                        self._cycle(rows[i])

    def draw(self, surf) -> None:
        veil(surf, 215)
        f = self.frame
        panel(surf, f, color=(8, 14, 30, 245), border=GOLD)
        text(surf, "TOUCH CONTROLS", (f.centerx, f.y + 20), 26, GOLD, bold=True, anchor="midtop")
        rows = self._rows()
        for i, (key, r) in enumerate(zip(rows, self._rects())):
            sel = i == self.index
            panel(surf, r, color=(24, 44, 76, 235) if sel else (10, 18, 36, 220),
                  border=GOLD if sel else (60, 80, 120), radius=6, corners=False)
            if key == "back":
                text(surf, "Done", r.center, 18, (255, 235, 190), bold=True, anchor="center")
                continue
            label = next(o[1] for o in self.OPTIONS if o[0] == key)
            text(surf, label, (r.x + 18, r.centery), 18, (255, 235, 190) if sel else (210, 220, 240), anchor="midleft")
            text(surf, f"<  {self._label(key)}  >", (r.right - 18, r.centery), 18, CYAN, bold=True,
                 anchor="midright")
        if rows[self.index] != "back":
            desc = next(o[3] for o in self.OPTIONS if o[0] == rows[self.index])
            for k, ln in enumerate(wrap(desc, 14, f.w - 60)[:2]):
                text(surf, ln, (f.centerx, f.bottom - 52 + k * 20), 14, (190, 205, 230), anchor="midtop")


# -----------------------------------------------------------------------------
def credits_lines(game) -> list[tuple[str, int, tuple]]:
    """(text, size, colour) rows used by the credits and the ending."""
    g, c, w = GOLD, CYAN, (225, 230, 245)
    return [
        ("STELLAR FORGE", 44, g), ("The Last Voyager", 22, c), ("", 30, w),
        ("ORIGINAL, ART & STORY BY", 16, c), ("Omdeep, Baburao and Uddhav", 24, w), ("", 30, w),
        ("Thank you for playing.", 26, g), ("The galaxy never ends.", 18, c),
    ]


class CreditsScene(Scene):
    menu = True
    music = "ending"
    is_overlay = False

    def __init__(self, game):
        super().__init__(game)
        self.backdrop = Backdrop(game)
        self.y = config.SCREEN_H + 20
        self.lines = credits_lines(game)

    def handle_event(self, e) -> None:
        if e.type == pygame.KEYDOWN and e.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE) or \
                e.type == pygame.MOUSEBUTTONDOWN:
            self.game.scenes.pop()

    def update(self, dt) -> None:
        self.backdrop.update(dt)
        speed = 120 if self.game.input.pressed()[pygame.K_DOWN] else 45
        self.y -= speed * dt
        total = sum(sz + 18 for _, sz, _ in self.lines)
        if self.y < -total:
            self.y = config.SCREEN_H + 20

    def draw(self, surf) -> None:
        self.backdrop.draw(surf)
        veil(surf, 120)
        y = self.y
        for msg, size, col in self.lines:
            if msg and -60 < y < config.SCREEN_H + 60:
                text(surf, msg, (config.SCREEN_W // 2, y), size, col, bold=size >= 22, anchor="midtop")
            y += size + 18
        text(surf, "Esc back  ·  hold Down to speed up", (config.SCREEN_W - 14, config.SCREEN_H - 10), 13,
             (130, 140, 170), anchor="bottomright")


# -----------------------------------------------------------------------------
class PauseScene(Scene):
    is_overlay = True
    menu = True

    def __init__(self, game, allow_save: bool = True):
        super().__init__(game)
        items = [("Resume", self._resume), ("Logbook", self._logbook)]
        if allow_save:
            items.append(("Save game", self._save))
        if game.net is not None:
            items.append(("Disconnect", self._disconnect))
        if game.state is not None and getattr(game, "space", None) is not None:
            # always here, in every mode (space, on foot, strongholds, co-op): with no Corps contact yet it
            # opens the emergency channel, so the option never vanishes
            items.append(("Hail Survey Corps", self._hail))
        if game.state is not None and (game.net is None or game.net.is_host):
            items.append(("World settings", self._world_settings))
        items += [("Settings", self._settings), ("Save & quit to title", self._title)]
        self.menu = Menu(items, 250, game)

    def _resume(self):
        self.game.scenes.pop()

    def _logbook(self):
        from .logbook import LogbookScene
        self.game.scenes.push(LogbookScene(self.game))

    def _save(self):
        self.game.save()
        self.game.toasts.add("Game saved", config.UI_GOOD)

    def _settings(self):
        self.game.scenes.push(SettingsScene(self.game))

    def _help(self):
        self.game.scenes.push(ControlsScene(self.game))

    def _world_settings(self):
        st = self.game.state
        self.game.scenes.push(WorldSettingsScene(self.game, st.world, creating=False, title=st.display_name))

    def _hail(self):
        self.game.scenes.pop()
        corps = getattr(self.game.space, "corps", None)
        if corps is not None:
            corps.hail()

    def _disconnect(self):
        self.game.stop_multiplayer()
        self.game.toasts.add("Disconnected from co-op", config.UI_WARN, 2.5)
        self.game.scenes.pop()

    def _title(self):
        if self.game.state and self.game.state.hull > 0 and self.game.state.pilot_hp > 0:
            self.game.save()
        self.game.stop_multiplayer()
        self.game.audio.loop("thrust", False)
        self.game.scenes.switch(TitleScene(self.game))

    def handle_event(self, e) -> None:
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            self._resume()
            return
        self.menu.handle(e)

    def update(self, dt) -> None:
        self.menu.update(dt)

    def draw(self, surf) -> None:
        veil(surf, 205)
        from ..ui.text import theme
        rows = self.menu.rects()
        box = pygame.Rect(0, 0, self.menu.width + 120, rows[-1].bottom - 112 + 36)
        box.midtop = (config.SCREEN_W // 2, 112)
        theme().panel(surf, box)              # the menu sits in its own panel, clear of the game behind
        text(surf, "PAUSED", (config.SCREEN_W // 2, 170), 44, GOLD, bold=True, anchor="center")
        st = self.game.state
        if st:
            from ..systems.achievements import rank
            text(surf, f"{rank(st)}  ·  played {fmt_time(st.play_time)}  ·  Keys {len(st.relics)}/3"
                       + (f"  ·  Shards {len(st.shards)}/5" if st.boss_defeated else ""),
                 (config.SCREEN_W // 2, 210), 15, (180, 200, 230), anchor="center")
        self.menu.draw(surf)


class HostScene(Scene):
    """Launch a co-op host via LAN/Direct-IP or Room-Code Relay."""
    is_overlay = True
    menu = True

    def __init__(self, game, slot: int | None = None):
        super().__init__(game)
        import os
        self.slot = slot
        self.started = False
        self.mode = ""
        self.ip = ""
        self.port = 0
        self.room_code = ""
        self.relay_addr = os.environ.get("STELLAR_RELAY", "127.0.0.1:50557")
        self.editing_relay = False
        self.error = ""
        self.menu = Menu([
            ("Host LAN / Direct IP", self._start_lan),
            ("Host Room Code (Relay)", self._start_relay),
            ("Edit Relay Server", self._toggle_relay_edit),
            ("World settings", self._world_settings),
            ("Back", self._back),
        ], 410, game, 420)
        self.menu.ROW = 44

    def _world_settings(self):
        if self.game.state is not None:
            self.game.scenes.push(WorldSettingsScene(self.game, self.game.state.world, creating=False,
                                                     title=self.game.state.display_name))

    def _started_menu(self):
        self.menu = Menu([("Continue to game", self._play), ("World settings", self._world_settings),
                          ("Back", self._back)], 420, self.game, 400)
        self.menu.ROW = 48

    @staticmethod
    def _parse_addr(addr: str, default_port: int = 50557) -> tuple[str, int]:
        raw = addr.strip()
        if ":" in raw:
            h, p = raw.rsplit(":", 1)
            return h.strip() or "127.0.0.1", int(p)
        return raw or "127.0.0.1", default_port

    def _start_lan(self):
        if self.started:
            return
        try:
            from ..core import android
            from ..net import local_ip
            android.multicast(True)              # answer LAN discovery probes on Android
            self.port = self.game.host_multiplayer(name=self._host_name())
            self.ip = local_ip()
            self.mode = "lan"
            self.started = True
            self.error = ""
            self._started_menu()
        except Exception as exc:
            self.error = str(exc)[:60]

    def _start_relay(self):
        if self.started:
            return
        try:
            rh, rp = self._parse_addr(self.relay_addr)
            self.room_code = self.game.host_relay(rh, rp, name=self._host_name())
            self.mode = "relay"
            self.started = True
            self.error = ""
            self._started_menu()
        except Exception as exc:
            self.error = str(exc)[:60]

    def _host_name(self) -> str:
        return (getattr(self.game.settings, "player_name", "") or "Voyager")[:16]

    def _toggle_relay_edit(self):
        self.editing_relay = not self.editing_relay
        _keyboard(self.editing_relay)

    def on_exit(self) -> None:
        _keyboard(False)                 # (the LAN lock stays while hosting; stop_multiplayer drops it)

    def _play(self):
        if not self.game.state:
            self.error = "Choose a world first"
            return
        self.game.enter_world()

    def _back(self):
        if self.started:
            self.game.stop_multiplayer()
        self.game.scenes.pop()

    def handle_event(self, e) -> None:
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                if self.editing_relay:
                    self.editing_relay = False
                else:
                    self._back()
                return
            if self.editing_relay:
                if e.key == pygame.K_RETURN:
                    self._toggle_relay_edit()
                elif e.key == pygame.K_BACKSPACE:
                    self.relay_addr = self.relay_addr[:-1]
                return
        if e.type == pygame.TEXTINPUT and self.editing_relay:
            self.relay_addr = (self.relay_addr + "".join(c for c in e.text if c.isprintable()))[:32]
            return
        self.menu.handle(e)

    def update(self, dt) -> None:
        self.menu.update(dt)          # Game.step already pumps the network every frame

    def draw(self, surf) -> None:
        veil(surf, 220)
        cx = config.SCREEN_W // 2
        text(surf, "HOST CO-OP", (cx, 128), 36, GOLD, bold=True, anchor="center")
        st = self.game.state
        if st is not None:
            where = f"World: {st.display_name}" + (f"  ·  Slot {self.slot + 1}" if self.slot is not None else "")
            text(surf, where, (cx, 166), 16, (255, 235, 190), anchor="center")
        if self.error:
            text(surf, f"Error: {self.error}", (cx, 200), 17, config.UI_DANGER, anchor="center")
        elif self.started and self.mode == "relay":
            text(surf, "Share this Room Code with friends:", (cx, 200), 18, CYAN, anchor="center")
            box = pygame.Rect(cx - 160, 224, 320, 74)
            panel(surf, box, color=(8, 20, 44, 240), border=GOLD, radius=8)
            text(surf, self.room_code, box.center, 44, (255, 235, 130), bold=True, anchor="center")
            n = self.game.net.peer_count() if self.game.net else 1
            from ..net import local_ip
            srv_info = f"{local_ip()}:{self._parse_addr(self.relay_addr)[1]}" if self.game._embedded_relay else self.relay_addr
            text(surf, f"{n} player{'s' if n != 1 else ''} connected  ·  Relay {srv_info}",
                 (cx, 322), 15, CYAN, anchor="center")
        elif self.started:
            text(surf, "Friends on your Wi-Fi / LAN can join via IP:", (cx, 200), 18, CYAN, anchor="center")
            box = pygame.Rect(cx - 210, 224, 420, 68)
            panel(surf, box, color=(8, 20, 44, 240), border=GOLD, radius=8)
            text(surf, f"{self.ip}:{self.port}", box.center, 30, (255, 255, 255), bold=True, anchor="center")
            n = self.game.net.peer_count() if self.game.net else 1
            text(surf, f"{n} player{'s' if n != 1 else ''} connected  ·  Auto-discovered on LAN",
                 (cx, 316), 15, CYAN, anchor="center")
        else:
            text(surf, "Host on LAN (same Wi-Fi) or via a Relay Room Code (any network).",
                 (cx, 205), 16, (200, 210, 230), anchor="center")
            col = GOLD if self.editing_relay else (130, 150, 180)
            blink = "_" if self.editing_relay and int(pygame.time.get_ticks() / 500) % 2 == 0 else ""
            text(surf, f"Relay: {self.relay_addr}{blink}", (cx, 245), 16, col, anchor="center")
            if self.editing_relay:
                text(surf, "type host:port, then press Done" if self.game.touch.active else "Type host:port and press Enter",
                     (cx, 272), 13, CYAN, anchor="center")
        self.menu.draw(surf)


class JoinScene(Scene):
    """Join a co-op host via LAN auto-discovery, Direct IP, or Room Code."""
    is_overlay = True
    menu = True

    def __init__(self, game):
        super().__init__(game)
        import os
        self.target = ""        # Host IP:Port OR 6-char Room Code
        self.relay_addr = os.environ.get("STELLAR_RELAY", "127.0.0.1:50557")
        self.name = getattr(game.settings, "player_name", "") or "Voyager"
        self.editing = None if config.IS_ANDROID else "target"   # target, relay, name (None: the menu)
        self.error = ""
        self.lan_hosts: list[dict] = []
        from ..core import android
        android.multicast(True)              # Android drops LAN broadcasts without this
        self._scan_lan()

    FIELDS = ("target", "relay", "name")
    LIMITS = {"target": 28, "relay": 32, "name": 16}

    def _field_rects(self) -> dict[str, pygame.Rect]:
        cx = config.SCREEN_W // 2
        touch = self.game.touch.active
        pitch, h = (58, 44) if touch else (44, 28)
        return {fid: pygame.Rect(cx - 130, 225 + i * pitch - h // 2, 300, h) for i, fid in enumerate(self.FIELDS)}

    def _focus(self, fid) -> None:
        self.editing = fid
        _keyboard(fid is not None, self._field_rects()[fid] if fid else None)

    def on_exit(self) -> None:
        _keyboard(False)
        from ..core import android
        android.multicast(False)

    def _remember_name(self) -> None:
        self.game.settings.player_name = self.name or "Voyager"
        self.game.settings.save()

    def _scan_lan(self) -> None:
        from ..net import discover_lan
        self.lan_hosts = discover_lan(timeout=0.25)
        items = []
        for h in self.lan_hosts[:3]:
            lbl = f"LAN: {h['name']} ({h['players']}/{h['max_players']})"
            items.append((lbl, lambda h=h: self._connect_lan(h)))
        items += [
            ("Connect (IP or Room Code)", self._connect),
            ("Rescan LAN", self._scan_lan),
            ("Back", self._back),
        ]
        self.menu = Menu(items, 445, self.game, 450)
        self.menu.ROW = 42

    def _connect_lan(self, h: dict) -> None:
        self._remember_name()
        try:
            self.game.join_multiplayer(h["ip"], port=int(h["port"]), name=self.name or "Voyager")
            self.game.scenes.pop()
        except Exception as exc:
            self.error = str(exc)[:60]
            self.game.stop_multiplayer()

    def _connect(self):
        self._remember_name()
        _keyboard(False)
        try:
            raw = self.target.strip()
            if not raw:
                self.error = "Enter a Host IP or 6-char Room Code"
                return
            # Heuristic: if it contains '.' or ':', treat as IP[:port]; otherwise Room Code via Relay
            if "." in raw or ":" in raw:
                if ":" in raw:
                    ip, p = raw.rsplit(":", 1)
                    port = int(p)
                else:
                    ip, port = raw, 50556
                self.game.join_multiplayer(ip.strip(), port=port, name=self.name or "Voyager")
            else:
                rh, rp = HostScene._parse_addr(self.relay_addr)
                self.game.join_relay(rh, rp, code=raw.upper(), name=self.name or "Voyager")
            self.game.scenes.pop()
        except Exception as exc:
            self.error = str(exc)[:60]
            self.game.stop_multiplayer()

    def _back(self):
        self.game.scenes.pop()

    def _value(self, fid) -> str:
        return {"target": self.target, "relay": self.relay_addr, "name": self.name}[fid]

    def _set(self, fid, val) -> None:
        if fid == "target":
            self.target = val
        elif fid == "relay":
            self.relay_addr = val
        else:
            self.name = val

    def handle_event(self, e) -> None:
        if e.type == pygame.TEXTINPUT and self.editing:
            cur = self._value(self.editing)
            add = "".join(ch for ch in e.text if ch.isprintable())
            self._set(self.editing, (cur + add)[:self.LIMITS[self.editing]])
            self.game.audio.play("ui", 0.2)
            return
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                if self.editing and config.IS_ANDROID:
                    self._focus(None)               # Back first closes the keyboard
                else:
                    self._back()
                return
            if e.key == pygame.K_TAB:
                order = list(self.FIELDS)
                self._focus(order[(order.index(self.editing) + 1) % 3] if self.editing in order else order[0])
                self.game.audio.play("ui", 0.3)
                return
            if e.key == pygame.K_BACKSPACE and self.editing:
                self._set(self.editing, self._value(self.editing)[:-1])
                return
            if self.editing and e.key == pygame.K_RETURN and config.IS_ANDROID:
                self._focus(None)                   # the phone keyboard's Done key
                return
            if self.editing and e.unicode and e.unicode.isprintable() and e.key != pygame.K_RETURN:
                return                              # typed letters arrive as TEXTINPUT; never drive the menu
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for fid, r in self._field_rects().items():
                if r.inflate(0, 14).collidepoint(e.pos):
                    self._focus(fid)
                    return
            if config.IS_ANDROID and self.editing:
                self._focus(None)
        self.menu.handle(e)

    def update(self, dt) -> None:
        self.menu.update(dt)

    def draw(self, surf) -> None:
        veil(surf, 220)
        cx = config.SCREEN_W // 2
        text(surf, "JOIN CO-OP", (cx, 140), 36, GOLD, bold=True, anchor="center")
        if self.error:
            text(surf, f"Error: {self.error}", (cx, 185), 16, config.UI_DANGER, anchor="center")
        rects = self._field_rects()
        labels = {"target": "IP or Room Code", "relay": "Relay Server", "name": "Your Name"}
        for fid in self.FIELDS:
            r = rects[fid]
            col = (255, 255, 255) if self.editing == fid else (160, 170, 190)
            box_col = GOLD if self.editing == fid else (60, 70, 90)
            text(surf, labels[fid], (r.x - 20, r.centery), 16, col, anchor="midright")
            blink = "_" if self.editing == fid and int(pygame.time.get_ticks() / 500) % 2 == 0 else ""
            pygame.draw.rect(surf, (4, 8, 20), r, border_radius=4)
            pygame.draw.rect(surf, box_col, r, 2, border_radius=4)
            text(surf, self._value(fid) + blink, (r.x + 10, r.centery), 17, (255, 255, 255), anchor="midleft")
        y0 = rects["name"].bottom + 12
        lan_info = f"{len(self.lan_hosts)} LAN game(s) found" if self.lan_hosts else "No LAN games found — use IP or Room Code"
        how = "tap a box to type" if self.game.touch.active else "Tab to switch fields"
        text(surf, f"{how}  ·  {lan_info}", (cx, y0), 13, CYAN, anchor="midtop")
        self.menu.draw(surf)


class GameOverScene(Scene):
    menu = True
    music = "silence"

    def __init__(self, game, reason: str):
        super().__init__(game)
        self.reason = reason
        self.t = 0.0
        items = []
        if config.SAVE_FILE.exists():
            items.append(("Continue from last save", self._continue))
        items += [("New game", lambda: game.scenes.push(NewGameScene(game, overwrite=True))),
                  ("Title screen", lambda: game.scenes.switch(TitleScene(game)))]
        self.menu = Menu(items, 380, game, 420)
        self.embers = [[random.uniform(0, config.SCREEN_W), random.uniform(0, config.SCREEN_H),
                        random.uniform(10, 40), random.uniform(1, 3)] for _ in range(70)]

    def _continue(self):
        if not self.game.continue_game():
            self.game.new_game()

    def handle_event(self, e) -> None:
        if self.t > 0.8:
            self.menu.handle(e)

    def update(self, dt) -> None:
        self.t += dt
        self.menu.update(dt)
        for em in self.embers:
            em[1] -= em[2] * dt
            if em[1] < -5:
                em[1] = config.SCREEN_H + 5

    def draw(self, surf) -> None:
        surf.fill((14, 2, 6))
        for x, y, _s, r in self.embers:
            pygame.draw.circle(surf, (120, 30, 30), (x, y), r)
        k = min(1, self.t)
        text(surf, "MISSION FAILED", (config.SCREEN_W // 2, 220), 56, (int(255 * k), 70, 70), bold=True, anchor="center")
        text(surf, self.reason, (config.SCREEN_W // 2, 290), 20, (230, 200, 200), anchor="center")
        if self.t > 0.8:
            self.menu.draw(surf)
