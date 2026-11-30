"""The opening cinematic: how the galaxy fell and why you woke up.

Seven short chapters, animated in code from the game's own sprites (no video,
so it runs the same on PC and Android), then a mission card that tells the
player exactly what to do first. Enter / tap skips a chapter, Esc / a long
press jumps to the mission card (which is never skipped).

    0 cold open      ORA's eye opens on a sleeping pod
    I   the Smiths   the Forge builds itself and seeds worlds; Keys and guardians
    II  Dravos       the Sun Key's light swallows a man and leaves the Warlord
    III the fall     the Forge is turned the other way; Earth-Prime breaks
    IV  the swarm    raiders pour into the lanes, spawn rain onto planets, guardians rage
    V   last stand   the Survey Corps fights, a dreadnought arrives, Haven calls for help
    VI  the voyager  a pod lands on frozen Aster; the pilot wakes - you
    title + mission card
"""
from __future__ import annotations

import math
import random

import pygame
from pygame.math import Vector2

from .. import config
from ..core.assets import glow
from ..core.assets import rot as _rot
from ..core.scene import Scene
from ..entities.bodies import gate_piece
from ..systems.particles import ParticleSystem
from ..ui.starfield import Starfield
from ..ui.text import text, wrap

GOLD = config.UI_GOLD
CYAN = (140, 210, 255)
RED = (255, 90, 80)
BAR = 72                      # letterbox bar height
# ships keep the sizes they have in the game at the Close camera (see the entities' draw code)
SHIP_SCALE = {"raider": 1.5, "fighter": 2, "tender": 2, "dread": 2}
BIOME_COL = {"desert": (230, 180, 100), "ice": (180, 230, 255), "forest": (90, 220, 120), "ocean": (80, 160, 255),
             "volcanic": (255, 110, 50), "toxic": (170, 255, 60), "crystal": (200, 140, 255)}

# (id, seconds, chapter title, music)
SHOTS = [
    ("cold", 6.0, "", "ending"),
    ("smiths", 20.0, "I  ·  THE SMITHS' GIFT", "ending"),
    ("dravos", 14.0, "II  ·  THE MAN WHO LISTENED", "ending"),
    ("fall", 18.0, "III  ·  THE FALL OF EARTH-PRIME", "boss"),
    ("swarm", 17.0, "IV  ·  THE SWARM", "boss"),
    ("corps", 17.0, "V  ·  THE LAST STAND", "boss"),
    ("voyager", 18.0, "VI  ·  THE VOYAGER", "ending"),
    ("title", 4.5, "", "title"),
    ("card", math.inf, "", "title"),
]
SHOT_IDS = [s[0] for s in SHOTS]

# narration in the bottom bar: (start, end, text)
CAPTIONS = {
    "smiths": [(0.8, 6.0, "Long ago, the Smiths of Anvar built the Stellar Forge."),
               (6.2, 11.6, "It took nothing... and gave worlds."),
               (12.0, 17.4, "They left three Keys, and great beasts to tend their gardens."),
               (17.6, 20.0, "Then they went away, to listen.")],
    "dravos": [(0.6, 6.6, "On Earth-Prime, Kael Dravos found the Sun Key. He stopped sleeping."),
               (6.9, 13.6, "He said he was listening. The Key listened back.")],
    "fall": [(13.9, 16.3, "The Sun Key tore free and fled home, to the other two."),
             (16.4, 18.0, "He has hunted the Keys ever since.")],
    "swarm": [(0.6, 7.6, "His swarm took the stars. Raiders hunted every lane..."),
              (8.3, 11.8, "...and his spawn crawled out on every world."),
              (12.4, 17.0, "Even the old guardians woke... in fury.")],
    "corps": [(0.5, 5.5, "The Survey Corps rose to stop them."),
              (8.9, 12.6, "Brave. Outnumbered."),
              (12.8, 14.3, "They failed.")],
    "voyager": [(0.6, 4.4, "Far out on frozen Aster, one pod was still asleep."),
                (12.4, 15.4, "One pilot, hidden in the ice for exactly this day."),
                (15.6, 18.0, "That pilot is you.")],
}
# spoken lines in a comm box (or shouted by the Warlord): (start, end, speaker, text)
LINES = {
    "fall": [(3.6, 8.8, "sparrow", "The sky just... folded. The oceans are lifting--"),
             (10.0, 13.6, "warlord", "ONE KEY WAS ENOUGH TO UNMAKE A WORLD.")],
    "corps": [(14.4, 17.0, "vey", "This is Haven. If anyone's still out there... please.")],
    "voyager": [(4.6, 8.4, "ai", "Forge signature detected. Wake condition met.")],
}
SPEAKERS = {"ai": ("ORA", "generated/portraits/ai.png", (160, 255, 180)),
            "vey": ("COMMANDER VEY  ·  HAVEN", "generated/portraits/vey.png", GOLD),
            "sparrow": ("DISTRESS  ·  FREIGHTER SPARROW", "generated/portraits/survivor.png", (255, 150, 120))}


def _k(x: float) -> float:
    return max(0.0, min(1.0, x))


def _ease(x: float) -> float:
    x = _k(x)
    return 1 - (1 - x) ** 3


def _scaled(img: pygame.Surface, k: float) -> pygame.Surface:
    return pygame.transform.scale(img, (max(1, int(img.get_width() * k)), max(1, int(img.get_height() * k))))


def _tint(img: pygame.Surface, color) -> pygame.Surface:
    out = img.copy()
    out.fill(color, special_flags=pygame.BLEND_RGB_MULT)
    return out


def _alpha(img: pygame.Surface, a: float) -> pygame.Surface:
    if a >= 0.999:
        return img
    out = img.copy()
    out.set_alpha(int(255 * _k(a)))
    return out


def _blit_c(surf, img, pos, a: float = 1.0) -> None:
    if a <= 0.01:
        return
    img = _alpha(img, a)
    surf.blit(img, img.get_rect(center=(int(pos[0]), int(pos[1]))))


def _glow(surf, pos, radius, color, intensity=1.0) -> None:
    if intensity <= 0.01 or radius < 4:
        return
    g = glow(max(4, int(radius) // 4 * 4), color, intensity)
    surf.blit(g, g.get_rect(center=(int(pos[0]), int(pos[1]))), special_flags=pygame.BLEND_ADD)


def _col(c, a: float):
    return tuple(int(v * _k(a)) for v in c[:3])


class IntroScene(Scene):
    menu = True

    def __init__(self, game, on_done):
        super().__init__(game)
        self.on_done = on_done
        self.done = False
        # story lines queued by the new game wait until the cinematic is over
        self._stash = list(game.dialogue.queue)
        game.dialogue.queue.clear()
        self.stars = Starfield(1977)
        self.particles = ParticleSystem(1400)
        self.buf = pygame.Surface((config.SCREEN_W, config.SCREEN_H))
        self.flash = 0.0
        self.shake = 0.0
        self.total = 0.0
        self.press_t: float | None = None       # touch / mouse hold to skip
        self._planets: dict = {}
        self._load_art()
        self.score = None                       # the scored soundtrack (core/intro_audio.py)
        if not game.headless and game.audio.enabled:
            try:
                from ..core.intro_audio import IntroScore
                self.score = IntroScore(game, SHOT_IDS)
            except Exception as exc:            # sound must never stop the story
                print(f"[intro] no score: {exc}")
        self._goto(0)

    # ------------------------------------------------------------------ assets
    def _load_art(self) -> None:
        a = self.game.assets
        self.img = {
            "eye": _scaled(a.image("generated/portraits/ai.png"), 4),
            "gate": a.image("generated/ships/forge_gate.png"),
            "boss": a.image("finalboss/boss.png"),
            "swing": [a.image(f"finalboss/boss_swing/bossSwordSwing{i}.png") for i in range(1, 5)],
            "alien": a.image("alien/alien.png", size=(40, 40)),
            "alien_l": a.image("alien/alien.png", size=(40, 40), flip_x=True),
            "orb": a.image("alien/orb.png", size=(26, 26)),
            "big_orb": _scaled(a.image("finalboss/orb.png"), 2),
            # the Warlord's raiders are the alien ships the player fights in space
            "raider": a.image("alien/alien_ship/alienShip.png", crop=True),
            "scout": a.image("generated/ships/scout.png"),
            "hauler": a.image("generated/ships/hauler.png"),
            "fighter": a.image("generated/ships/corps_fighter.png", crop=True),
            "tender": a.image("generated/ships/corps_tender.png", crop=True),
            "dread": a.image("generated/ships/dreadnought.png", crop=True),
            "station": _scaled(a.image("generated/space/station.png"), 3),
            # the rocket at its in-game size next to the pilot (surface scene: cropped, x3)
            "rocket": _scaled(a.image("rocket/rocket.png", crop=True), 3),
            "flame": _scaled(a.image("rocket/centreflame.png", crop=True), 3),
            "pilot": _scaled(a.image("player/mainCharStill.png"), 2),
            "pilot_swing": [_scaled(a.image(f"player/swing/swordSwing{i}.png"), 2) for i in range(1, 5)],
            "pilot_sword": [_scaled(a.image(f"player/sword/mainCharSword{i}.png"), 2) for i in range(1, 5)],
            "wyrm": _scaled(a.image("generated/bosses/wyrm_head.png"), 4),
            "wyrm_seg": _scaled(a.image("generated/bosses/wyrm_segment.png"), 4),
            "keys": [a.image(f"generated/ui/icons/key_{b}.png", size=(48, 48)) for b in ("desert", "ice", "forest")],
        }
        guardians = {"desert": "wyrm_head", "ice": "golem", "volcanic": "titan", "crystal": "queen",
                     "ocean": "leviathan"}
        self.img["guardians"] = {}
        for biome, name in guardians.items():
            g = a.image(f"generated/bosses/{name}.png")
            self.img["guardians"][biome] = _scaled(g, 76 / g.get_height())
        self.portraits = {spk: _scaled(a.image(path), 2) for spk, (_n, path, _c) in SPEAKERS.items()}
        if a.exists("generated/ui/logo_1x.png"):
            self.logo = a.image("generated/ui/logo_1x.png")
        else:
            from ..ui.backdrop import logo
            self.logo = logo("STELLAR FORGE", 4)

    def _planet(self, biome: str, size: int, seed: int = 11) -> pygame.Surface:
        """Planets are painted once (numpy) and kept; big horizons are painted at half size."""
        key = (biome, size, seed)
        if key not in self._planets:
            from ..world.planet_art import render_planet
            if size > 400:
                self._planets[key] = _scaled(render_planet(seed, None, False, False, biome=biome, size=size // 2), 2)
            else:
                self._planets[key] = render_planet(seed, None, False, False, biome=biome, size=size)
        return self._planets[key]

    # ------------------------------------------------------------------ timeline
    @property
    def music(self) -> str:
        """The game's jukebox stays quiet under the score, and returns for the mission card."""
        return "title" if self.shot == "card" else "silence"

    @property
    def shot(self) -> str:
        return SHOTS[self.index][0]

    def _goto(self, i: int) -> None:
        self.index = min(i, len(SHOTS) - 1)
        self.lt = 0.0
        self.particles.clear()
        self.shake = 0.0
        self.rng = random.Random(1000 + self.index)
        if self.score is not None:
            self.score.play(self.shot, keep_tail=self.shot == "card")
        setup = getattr(self, f"_setup_{self.shot}", None)
        if setup is not None:
            setup()

    def _next(self) -> None:
        if self.shot == "card":
            if self.lt > 0.5:
                self._finish()
            return
        self._goto(self.index + 1)

    def _skip_to_card(self) -> None:
        if self.shot != "card":
            self._goto(SHOT_IDS.index("card"))

    def _finish(self) -> None:
        if self.done:
            return
        self.done = True
        if self.score is not None:
            self.score.close()
        self.on_done()
        if self._stash:
            self.game.dialogue.say(self._stash)

    def on_exit(self) -> None:
        if self.score is not None:
            self.score.close()

    def on_enter(self) -> None:
        self.game.toasts.items.clear()
        self.game.banner.t = 0.0
        self.game.audio.loop("thrust", False)

    # ------------------------------------------------------------------ input
    def handle_event(self, e) -> None:
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                if self.shot == "card":
                    self._next()
                else:
                    self._skip_to_card()
            elif e.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER, pygame.K_e):
                self._next()
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            self.press_t = 0.0
        elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            if self.press_t is not None and self.press_t < 0.6:
                self._next()
            self.press_t = None

    # ------------------------------------------------------------------ update
    def update(self, dt) -> None:
        self.lt += dt
        self.total += dt
        if self.press_t is not None:
            self.press_t += dt
            if self.press_t > 0.8:
                self.press_t = None
                self._skip_to_card()
        if self.score is not None:
            self.score.update(self.lt)
        step = getattr(self, f"_update_{self.shot}", None)
        if step is not None:
            step(dt)
        self.particles.update(dt)
        self.flash = max(0.0, self.flash - dt * 1.5)
        self.shake = max(0.0, self.shake - dt * 22)
        if self.lt >= SHOTS[self.index][1]:
            self._goto(self.index + 1)

    # ------------------------------------------------------------------ draw
    def draw(self, surf) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        if self.buf.get_size() != (W, H):
            self.buf = pygame.Surface((W, H))
        buf = self.buf
        buf.fill((2, 3, 10))
        getattr(self, f"_draw_{self.shot}")(buf, self.lt)
        self.particles.draw(buf, lambda p: p)
        sid, dur, chapter, _m = SHOTS[self.index]
        if dur != math.inf:                         # fade each chapter in from and out to black
            a = 1 - _k(min(self.lt / 0.5, (dur - self.lt) / 0.45))
            if a > 0:
                shade = pygame.Surface((W, H), pygame.SRCALPHA)
                shade.fill((0, 0, 0, int(255 * a)))
                buf.blit(shade, (0, 0))
        surf.fill((0, 0, 0))
        off = (random.uniform(-1, 1) * self.shake, random.uniform(-1, 1) * self.shake) if self.shake > 0.5 else (0, 0)
        surf.blit(buf, off)
        self._draw_lines(surf)
        # letterbox (retracts for the title and the mission card)
        bar = BAR
        if sid == "title":
            bar = int(BAR * (1 - _ease(self.lt / 1.2)))
        elif sid == "card":
            bar = 0
        if bar:
            surf.fill((0, 0, 0), (0, 0, W, bar))
            surf.fill((0, 0, 0), (0, H - bar, W, bar))
        if chapter and self.lt < 4.0:
            a = _k(min((self.lt - 0.3) / 0.6, (4.0 - self.lt) / 0.8))
            text(surf, chapter, (40, bar // 2), 16, _col(GOLD, a), bold=True, anchor="midleft")
        for t0, t1, msg in CAPTIONS.get(sid, ()):
            if t0 <= self.lt < t1:
                a = _k(min((self.lt - t0) / 0.5, (t1 - self.lt) / 0.4))
                shown = msg[:int((self.lt - t0) * 45) + 1]
                big = msg in ("They failed.", "That pilot is you.")
                col = GOLD if msg == "That pilot is you." else (230, 232, 248)
                text(surf, shown, (W // 2, H - bar // 2), 30 if big else 24, _col(col, a),
                     bold=big, anchor="center")
        if sid != "card":
            touch = getattr(self.game, "touch", None)
            hint = "tap: next   hold: skip" if touch is not None and touch.enabled else "Enter: next   Esc: skip"
            text(surf, hint, (W - 24, max(16, bar // 2)), 12, (110, 120, 150), anchor="midright")
        if self.flash > 0:
            fl = pygame.Surface((W, H))
            fl.fill((255, 244, 226))
            fl.set_alpha(int(255 * min(1.0, self.flash)))
            surf.blit(fl, (0, 0))

    def _draw_lines(self, surf) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        for t0, t1, spk, msg in LINES.get(self.shot, ()):
            if not t0 <= self.lt < t1:
                continue
            a = _k(min((self.lt - t0) / 0.35, (t1 - self.lt) / 0.35))
            shown = msg[:int((self.lt - t0) * 38) + 1]
            if spk == "warlord":                    # the villain shouts across the whole screen
                jit = 3 if self.lt - t0 < 0.6 else 1
                pos = (W // 2 + random.randint(-jit, jit), int(H * 0.2) + random.randint(-jit, jit))
                text(surf, shown, pos, 36, _col(RED, a), bold=True, anchor="center", outline=True)
                continue
            name, _path, col = SPEAKERS[spk]
            box = pygame.Rect(0, 0, 820, 108)
            box.midbottom = (W // 2, H - BAR - 14)
            shade = pygame.Surface(box.size, pygame.SRCALPHA)
            shade.fill((4, 8, 20, int(225 * a)))
            surf.blit(shade, box.topleft)
            pygame.draw.rect(surf, _col(col, a), box, 2, border_radius=6)
            face = _alpha(self.portraits[spk], a)
            if spk == "sparrow" and random.random() < 0.25:      # a broken signal
                face = _alpha(face, a * 0.4)
            surf.blit(face, face.get_rect(midleft=(box.x + 14, box.centery)))
            text(surf, name, (box.x + 120, box.y + 14), 13, _col(col, a), bold=True)
            for i, ln in enumerate(wrap(shown, 20, box.w - 140)[:2]):
                text(surf, ln, (box.x + 120, box.y + 42 + i * 28), 20, _col((235, 238, 250), a))

    # ================================================================== shots
    # ---- 0: cold open ------------------------------------------------------
    def _draw_cold(self, buf, lt) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        c = (W // 2, H // 2 - 30)
        a = _k(min((lt - 0.8) / 0.6, (6.0 - lt) / 0.8))
        if a <= 0:
            return
        _glow(buf, c, 150 + 12 * math.sin(lt * 3), (160, 255, 180), 0.35 * a)
        eye = self.img["eye"]
        r = eye.get_rect(center=c)
        buf.blit(_alpha(eye, a), r)
        lid = int((1 - _ease((lt - 1.0) / 1.4)) * r.h / 2)      # the eyelids part
        if lid > 0:
            buf.fill((2, 3, 10), (r.x, r.y, r.w, lid))
            buf.fill((2, 3, 10), (r.x, r.bottom - lid, r.w, lid))
        msg = "POD 7   ·   PILOT V.   ·   STATUS: SLEEPING"
        if lt > 2.4:
            text(buf, msg[:int((lt - 2.4) * 30) + 1], (c[0], r.bottom + 50), 18, _col(CYAN, a), anchor="center")

    # ---- I: the Smiths -------------------------------------------------------
    PLANETS = [("ocean", (-470, 50)), ("crystal", (-340, -165)), ("ice", (330, -165)), ("volcanic", (470, 50)),
               ("desert", (-300, 190)), ("toxic", (300, 190)), ("forest", (0, 215))]

    def _setup_smiths(self) -> None:
        for i, (b, _o) in enumerate(self.PLANETS):
            self._planet(b, 110 if b == "forest" else 80, seed=11 + i)

    def _update_smiths(self, dt) -> None:
        C = self._center()
        lt = self.lt
        for i, (b, off) in enumerate(self.PLANETS):
            t0 = 4.5 + i * 0.9
            if t0 <= lt < t0 + 0.6:                              # a spark carries each world out of the Forge
                p = C.lerp(C + Vector2(off), _ease((lt - t0) / 0.6))
                self.particles.emit(p.x, p.y, self.rng.uniform(-30, 30), self.rng.uniform(-30, 30), 0.6,
                                    self.rng.uniform(2, 4), BIOME_COL[b], drag=2, glow=True)
        if 17.6 < lt < 19.6 and self.rng.random() < dt * 30:     # the Makers leave, to listen
            v = Vector2(config.SCREEN_W + 100, -100) - C
            v.scale_to_length(self.rng.uniform(500, 800))
            self.particles.emit(C.x, C.y, v.x, v.y, 2.0, self.rng.uniform(2, 3), (140, 255, 230), glow=True)

    def _center(self) -> Vector2:
        return Vector2(config.SCREEN_W / 2, config.SCREEN_H / 2 - 20)

    def _draw_smiths(self, buf, lt) -> None:
        C = self._center()
        self.stars.draw(buf, lt * 12, lt * 3)
        gate = self.img["gate"]
        GS = 2
        dim = 1 - 0.6 * _k((lt - 17.6) / 1.5)
        if lt < 3.5:                                             # nine pieces fly together
            gw, gh = gate.get_size()
            for k in range(9):
                rect = pygame.Rect(gate_piece(gate, k))
                piece = gate.subsurface(rect)
                target = C + (Vector2(rect.center) - Vector2(gw / 2, gh / 2)) * GS
                start = C + Vector2(1, 0).rotate(k * 40 + 20) * 760
                e = _ease((lt - 0.2 - k * 0.15) / 2.2)
                img = _rot(piece, (1 - e) * 220, GS)
                _blit_c(buf, img, start.lerp(target, e), _k(lt * 2))
        else:
            _glow(buf, C, 230 + 15 * math.sin(lt * 2), (255, 200, 120), (0.55 + 0.1 * math.sin(lt * 3)) * dim)
            _blit_c(buf, _rot(gate, lt * 6, GS), C)
        for i, (b, off) in enumerate(self.PLANETS):
            t0 = 4.5 + i * 0.9 + 0.6
            if lt < t0:
                continue
            e = _ease((lt - t0) / 0.7)
            p = C + Vector2(off)
            img = self._planet(b, 110 if b == "forest" else 80, seed=11 + i)
            _glow(buf, p, img.get_width() * 0.9, BIOME_COL[b], 0.35 * e * dim)
            _blit_c(buf, _scaled(img, max(0.05, e)), p)
            if 14.0 <= lt < 18.6 and b in self.img["guardians"]:     # the guardians on their worlds
                k = ["desert", "ice", "volcanic", "crystal", "ocean"].index(b)
                ga = _k(min((lt - 14.0 - k * 0.3) / 0.5, (18.6 - lt) / 0.6))
                g = self.img["guardians"][b]
                gp = p + Vector2(0, -img.get_height() / 2 - g.get_height() / 2 + 14)
                _glow(buf, gp, 60, (255, 120, 80), 0.3 * ga)
                _blit_c(buf, g, gp, ga)
        if 12.0 <= lt < 18.2:                                    # three Keys
            for i, key in enumerate(self.img["keys"]):
                ka = _k(min((lt - 12.2 - i * 0.4) / 0.4, (18.2 - lt) / 0.6))
                kp = C + Vector2((i - 1) * 74, 0)
                _glow(buf, kp, 46, (255, 215, 120), 0.6 * ka)
                _blit_c(buf, key, kp, ka)

    # ---- II: Dravos ------------------------------------------------------------
    def _earth_pos(self) -> Vector2:
        return Vector2(config.SCREEN_W * 0.38, config.SCREEN_H * 0.56)

    def _setup_dravos(self) -> None:
        self._planet("forest", 260)

    def _draw_dravos(self, buf, lt) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        self.stars.draw(buf, lt * 8, lt * 2)
        E = self._earth_pos()
        earth = self._planet("forest", 260)
        ang = lt * 0.55
        ship_p = E + Vector2(math.cos(ang) * 200, math.sin(ang) * 70)
        ship = _rot(self.img["hauler"], -math.degrees(ang) - 180, 0.75)
        behind = math.sin(ang) < 0
        if behind:
            _blit_c(buf, ship, ship_p)
        _glow(buf, E, 170, (90, 220, 140), 0.25)
        _blit_c(buf, earth, E)
        if not behind:
            _blit_c(buf, ship, ship_p)
        if lt > 2.0:                                             # the Sun Key wakes on the ship
            g = _ease((lt - 2.0) / 8.0)
            pulse = 1 + 0.08 * math.sin(lt * (4 + 8 * g))
            _glow(buf, ship_p, (24 + 560 * g) * pulse, (255, 200, 90), 0.5 + 0.5 * g)
            _blit_c(buf, self.img["keys"][0], ship_p, 1 - _k((lt - 8) / 2))
        if lt > 9.0:                                             # ...and leaves something else behind
            bp = (W * 0.63, H * 0.46)
            boss = _scaled(self.img["boss"], 4)
            sil = _tint(boss, (0, 0, 0))
            reveal = _k((lt - 11.4) / 1.6)
            _blit_c(buf, sil, bp, _k((lt - 9.0) / 1.8) * (1 - reveal))
            if reveal > 0:
                _glow(buf, bp, 200, (255, 60, 50), 0.4 * reveal)
                _blit_c(buf, boss, bp, reveal)

    def _update_dravos(self, dt) -> None:
        if 11.4 <= self.lt < 11.5:
            self.shake = 10

    # ---- III: the fall of Earth-Prime ---------------------------------------
    def _setup_fall(self) -> None:
        self._planet("forest", 260)
        for b in ("desert", "ice", "forest"):
            self._planet(b, 60, seed=40)
        rng = self.rng
        self.cracks = []
        for _ in range(9):
            pts = [Vector2(rng.uniform(-20, 20), rng.uniform(-20, 20))]
            a = rng.uniform(0, 360)
            for _s in range(9):
                a += rng.uniform(-35, 35)
                pts.append(pts[-1] + Vector2(1, 0).rotate(a) * rng.uniform(10, 18))
            self.cracks.append(pts)
        self.fleet = [(Vector2(rng.uniform(-80, 80), rng.uniform(-80, 80)), rng.uniform(-50, 10), rng.choice(
            ["scout", "hauler"]), rng.uniform(0, 1.2)) for _ in range(7)]
        self.chunks = []
        self.boomed = False

    def _gate_pos(self) -> Vector2:
        return Vector2(config.SCREEN_W * 0.2, config.SCREEN_H * 0.48)

    def _fall_planet_pos(self) -> Vector2:
        return Vector2(config.SCREEN_W * 0.66, config.SCREEN_H * 0.5)

    def _update_fall(self, dt) -> None:
        lt, rng = self.lt, self.rng
        G, P = self._gate_pos(), self._fall_planet_pos()
        if 3.0 < lt < 9.0:                                       # sparks along the beam
            for _ in range(3):
                q = G.lerp(P, rng.random())
                self.particles.emit(q.x, q.y, rng.uniform(-40, 40), rng.uniform(-40, 40), 0.4,
                                    rng.uniform(2, 4), (255, 120, 90), drag=2, glow=True)
        if 5.0 < lt < 9.0:                                       # the oceans lift into space
            for _ in range(4):
                a = rng.uniform(0, math.tau)
                q = P + Vector2(math.cos(a), math.sin(a)) * 128
                v = Vector2(math.cos(a), math.sin(a)) * rng.uniform(20, 70)
                self.particles.emit(q.x, q.y, v.x, v.y - 10, rng.uniform(1.5, 3.0), rng.uniform(2, 4),
                                    rng.choice([(80, 160, 255), (120, 200, 255), (200, 235, 255)]))
        if lt >= 9.0 and not self.boomed:
            self.boomed = True
            self.flash, self.shake = 1.0, 30
            self.particles.explosion(P.x, P.y, 3.5)
            for _ in range(160):
                v = Vector2(1, 0).rotate(rng.uniform(0, 360)) * rng.uniform(80, 520)
                self.particles.emit(P.x, P.y, v.x, v.y, rng.uniform(0.8, 2.2), rng.uniform(3, 7),
                                    rng.choice([(90, 200, 110), (80, 150, 255), (150, 120, 90), (255, 200, 140)]),
                                    drag=1.2)
            earth = self._planet("forest", 260)
            w, h = earth.get_size()
            for qx in (0, 1):
                for qy in (0, 1):
                    piece = earth.subsurface((qx * w // 2, qy * h // 2, w // 2, h // 2)).copy()
                    d = Vector2(qx - 0.5, qy - 0.5).normalize()
                    self.chunks.append([piece, d * w * 0.25, d * rng.uniform(40, 70), rng.uniform(-40, 40)])
        if 13.8 < lt < 16.2:
            p = self._key_path(lt)
            self.particles.emit(p.x, p.y, 0, 0, 0.6, 4, (255, 210, 110), glow=True)

    def _key_path(self, lt) -> Vector2:
        W, H = config.SCREEN_W, config.SCREEN_H
        start = self._gate_pos() + Vector2(60, -30)
        end = Vector2(W * 0.58, H * 0.74)
        e = _ease((lt - 13.8) / 2.4)
        mid = Vector2(W * 0.45, H * 0.15)
        return start.lerp(mid, e).lerp(mid.lerp(end, e), e)

    def _draw_fall(self, buf, lt) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        self.stars.draw(buf, lt * 6, lt * 2)
        G, P = self._gate_pos(), self._fall_planet_pos()
        heat = _k(lt / 3.0)
        red = _tint(self.img["gate"], (255, int(160 - 90 * heat), int(150 - 100 * heat)))
        _glow(buf, G, 170 + 40 * heat, (255, 70, 50), 0.4 + 0.4 * heat)
        _blit_c(buf, _rot(red, -(lt * 20 + lt * lt * 22), 1.5), G)
        if 3.0 < lt < 9.0:                                       # the Forge, turned the other way
            wdt = int(8 + 6 * math.sin(lt * 40))
            pygame.draw.line(buf, (255, 60, 50), G, P, max(4, wdt + 8))
            pygame.draw.line(buf, (255, 230, 210), G, P, max(2, wdt // 2))
            _glow(buf, P, 160, (255, 80, 60), 0.5)
        if lt < 9.0:
            earth = self._planet("forest", 260)
            _blit_c(buf, earth, P)
            if lt > 4.0:
                n = int(_k((lt - 4.0) / 4.5) * 9) + 1
                for pts in self.cracks:
                    seg = [(P + q) for q in pts[:n]]
                    if len(seg) > 1:
                        pygame.draw.lines(buf, (255, 150, 70), False, seg, 3)
            for off, heading, kind, delay in self.fleet:             # the fleet runs
                if lt > 4.5 + delay:
                    k = lt - 4.5 - delay
                    p = P + off + Vector2(1, 0).rotate(heading) * (k * 210)
                    _blit_c(buf, _rot(self.img[kind], -(heading + 90), 0.5), p)
        else:
            k = lt - 9.0
            for piece, off, vel, spin in self.chunks:
                _blit_c(buf, _rot(piece, spin * k), P + off + vel * k, 1 - _k((k - 2.5) / 2.5))
        if lt > 9.6:                                             # the Warlord, in front of his Forge
            ba = _k((lt - 9.6) / 0.8)
            _glow(buf, G, 140, (255, 50, 40), 0.35 * ba)
            _blit_c(buf, _scaled(self.img["boss"], 2.5), G + Vector2(0, 10), ba)
        if lt > 13.6:                                            # the Sun Key escapes to its home world
            ka = _k((lt - 13.6) / 0.6)
            for i, (b, pos) in enumerate((("desert", (0.58, 0.74)), ("ice", (0.80, 0.26)),
                                          ("forest", (0.88, 0.70)))):
                p = Vector2(W * pos[0], H * pos[1])
                _blit_c(buf, self._planet(b, 60, seed=40), p, ka)
                home = i > 0 or lt > 16.2
                if home:
                    _glow(buf, p, 40 + 6 * math.sin(lt * 4 + i), (255, 210, 110), 0.7 * ka)
                    _blit_c(buf, self.img["keys"][i], p + Vector2(0, -44), ka)
            if lt < 16.2:
                kp = self._key_path(lt)
                _glow(buf, kp, 50, (255, 210, 110), 1.0)
                _blit_c(buf, self.img["keys"][0], kp)

    # ---- IV: the swarm -------------------------------------------------------------
    def _setup_swarm(self) -> None:
        self.aliens: list[list] = []                    # [pos, vel, phase]
        self.raiders: list[list] = []                   # [pos, vel]
        self.meteors: list[list] = []                   # [pos, vel]
        self.crawlers: list[list] = []                  # [x, dir, phase]
        self._planet("desert", 1800, seed=21)

    def _horizon(self) -> tuple[Vector2, float]:
        """Centre and radius of the big planet whose top edge is the horizon."""
        W, H = config.SCREEN_W, config.SCREEN_H
        R = 900.0
        return Vector2(W / 2, H - 240 + R), R

    def _arc_y(self, x: float) -> float:
        c, R = self._horizon()
        dx = max(-R + 1, min(R - 1, x - c.x))
        return c.y - math.sqrt(R * R - dx * dx)

    def _update_swarm(self, dt) -> None:
        W = config.SCREEN_W
        lt, rng = self.lt, self.rng
        gate = Vector2(W / 2, config.SCREEN_H * 0.36)
        if 1.5 < lt < 7.4:
            for _ in range(int(rng.random() + dt * 16)):
                v = Vector2(1, 0).rotate(rng.uniform(0, 360)) * rng.uniform(120, 260)
                self.aliens.append([Vector2(gate), v, rng.uniform(0, 6)])
            if rng.random() < dt * 2.2 and len(self.raiders) < 12:
                side = rng.choice((-1, 1))
                self.raiders.append([Vector2(gate), Vector2(side * rng.uniform(200, 320), rng.uniform(-90, 120))])
        for a in self.aliens:
            a[0] += a[1] * dt
            a[2] += dt
        for r in self.raiders:
            r[0] += r[1] * dt
        if 8.3 < lt < 11.8 and rng.random() < dt * 5:            # spawn rains onto a world
            x = rng.uniform(W * 0.1, W * 0.9)
            self.meteors.append([Vector2(x - 260, -40), Vector2(260, 640) * rng.uniform(0.8, 1.1)])
            self.game.audio.play("intro_whistle", 0.35)
        for m in list(self.meteors):
            m[0] += m[1] * dt
            self.particles.emit(m[0].x, m[0].y, 0, 0, 0.35, 4, (255, 170, 80), glow=True)
            if m[0].y >= self._arc_y(m[0].x):
                self.meteors.remove(m)
                self.particles.burst(m[0].x, m[0].y, 14, 160, [(255, 170, 80), (220, 180, 120)], life=(0.2, 0.6))
                self.crawlers.append([m[0].x, rng.choice((-1, 1)), rng.uniform(0, 6)])
                self.game.audio.play("intro_thud", 0.5)
        for c in self.crawlers:
            c[0] += c[1] * 40 * dt
            c[2] += dt
        if 12.0 <= lt < 12.08:
            self.shake = 22
            x, y = config.SCREEN_W / 2, self._arc_y(config.SCREEN_W / 2)
            for _ in range(70):
                v = Vector2(rng.uniform(-260, 260), rng.uniform(-520, -120))
                self.particles.emit(x, y, v.x, v.y, rng.uniform(0.6, 1.4), rng.uniform(3, 6),
                                    rng.choice([(230, 190, 120), (200, 160, 100), (255, 220, 160)]), gravity=600)

    def _draw_swarm(self, buf, lt) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        if lt < 8.0:
            self.stars.draw(buf, lt * 10, lt * 3)
            gate = Vector2(W / 2, H * 0.36)
            red = _tint(self.img["gate"], (255, 90, 70))
            _glow(buf, gate, 200, (255, 60, 50), 0.6)
            _blit_c(buf, _rot(red, -lt * 40, 1.6), gate)
            for a in self.aliens:
                wob = Vector2(0, math.sin(a[2] * 6) * 6)
                _blit_c(buf, self.img["alien" if a[1].x > 0 else "alien_l"], a[0] + wob)
            for r in self.raiders:
                ang = math.degrees(math.atan2(r[1].x, -r[1].y))
                _blit_c(buf, _rot(self.img["raider"], -ang, SHIP_SCALE["raider"]), r[0])
            # the Warlord raises his sword (swing frames), then holds it high
            f = int(_k((lt - 0.6) / 0.8) * 3.99)
            img = self.img["swing"][f] if lt < 2.2 else self.img["boss"]
            _blit_c(buf, _scaled(img, 3), (W / 2, H * 0.56), _k(lt / 0.6))
            return
        # a world, seen from low orbit
        self.stars.draw(buf, 400 + lt * 4, lt)
        c, R = self._horizon()
        if lt > 12.0:                                            # the Sand Wyrm erupts
            e = _ease((lt - 12.0) / 1.2)
            top = self._arc_y(W / 2)
            head_y = top + 140 - 300 * e + math.sin(lt * 3) * 6
            for i in range(3, 0, -1):
                seg = self.img["wyrm_seg"]
                _blit_c(buf, seg, (W / 2 - i * 26 * e, head_y + i * 90))
            _blit_c(buf, self.img["wyrm"], (W / 2, head_y))
        buf.blit(self._planet("desert", 1800, seed=21), self._planet("desert", 1800, seed=21).get_rect(center=c))
        for m in self.meteors:
            _glow(buf, m[0], 26, (255, 150, 60), 0.8)
            _blit_c(buf, self.img["orb"], m[0])
        for x, _d, ph in self.crawlers:
            hop = abs(math.sin(ph * 5)) * 16
            img = self.img["alien" if _d > 0 else "alien_l"]
            buf.blit(img, img.get_rect(midbottom=(int(x), int(self._arc_y(x) + 6 - hop))))
        if lt > 13.6:                                            # the other guardians, roused
            order = ["ice", "volcanic", "crystal", "ocean"]
            for i, b in enumerate(order):
                ga = _k(min((lt - 13.8 - i * 0.45) / 0.4, (17.0 - lt) / 0.5))
                p = (W * (0.2 + 0.2 * i), H * 0.3)
                _glow(buf, p, 70, (255, 70, 60), 0.45 * ga)
                _blit_c(buf, self.img["guardians"][b], p, ga)

    # ---- V: the Survey Corps' last stand ---------------------------------------
    def _setup_corps(self) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        rng = self.rng
        form = [(0, 0), (-100, -115), (-100, 115), (-200, -230), (-200, 230), (-300, 0), (-300, -115), (-300, 115)]
        self.allies = [{"kind": "tender" if i >= 6 else "fighter", "off": Vector2(o),
                        "die": [10.8, 11.3, 11.7, 12.2, 12.6, 13.0, 13.3, 13.6][i], "fire": rng.uniform(0, 1)}
                       for i, o in enumerate(form)]
        self.foes = [{"off": Vector2(rng.uniform(-20, 60) + (i % 2) * 60, (i - 2.5) * 96), "die": d,
                      "fire": rng.uniform(0, 1)} for i, d in enumerate([6.5, 99, 7.4, 99, 8.1, 99])]
        self.shots: list[list] = []          # [pos, vel, colour, life]
        self.boomed_ids: set = set()
        self._ally_anchor = Vector2(W * 0.46, H * 0.5)
        self._foe_anchor = Vector2(W * 0.66, H * 0.5)

    def _ally_pos(self, s, lt) -> Vector2:
        e = _ease(lt / 4.0)
        base = Vector2(-120, config.SCREEN_H * 0.5).lerp(self._ally_anchor, e)
        return base + s["off"] + Vector2(0, math.sin(lt * 2 + s["off"].y) * 6)

    def _foe_pos(self, s, lt) -> Vector2:
        e = _ease((lt - 3.0) / 3.0)
        base = Vector2(config.SCREEN_W + 160, config.SCREEN_H * 0.5).lerp(self._foe_anchor, e)
        return base + s["off"] + Vector2(0, math.sin(lt * 2.4 + s["off"].y) * 6)

    def _dread_pos(self, lt) -> Vector2:
        W, H = config.SCREEN_W, config.SCREEN_H
        return Vector2(W + 220, H * 0.5).lerp(Vector2(W * 0.88, H * 0.5), _ease((lt - 8.8) / 1.8))

    def _update_corps(self, dt) -> None:
        lt, rng = self.lt, self.rng
        allies = [s for s in self.allies if lt < s["die"]]
        foes = [s for s in self.foes if lt < s["die"] and lt > 3.5]
        if 5.0 < lt < 14.0:
            for s in allies:
                s["fire"] -= dt
                if s["fire"] <= 0 and foes:
                    s["fire"] = rng.uniform(0.35, 0.7)
                    a, b = self._ally_pos(s, lt), self._foe_pos(rng.choice(foes), lt)
                    self.shots.append([a, (b - a).normalize() * 900, (140, 230, 255), 1.0])
                    if rng.random() < 0.35:
                        self.game.audio.play("intro_pew_a", 0.5)
            for s in foes:
                s["fire"] -= dt
                if s["fire"] <= 0 and allies:
                    s["fire"] = rng.uniform(0.4, 0.8)
                    a, b = self._foe_pos(s, lt), self._ally_pos(rng.choice(allies), lt)
                    self.shots.append([a, (b - a).normalize() * 800, (255, 110, 90), 1.0])
                    if rng.random() < 0.35:
                        self.game.audio.play("intro_pew_r", 0.5)
            if lt > 10.4 and rng.random() < dt * 3 and allies:
                a, b = self._dread_pos(lt), self._ally_pos(rng.choice(allies), lt)
                self.shots.append([a + Vector2(-90, 0), (b - a).normalize() * 520, "orb", 1.8])
        for sh in list(self.shots):
            sh[0] = sh[0] + sh[1] * dt
            sh[3] -= dt
            if sh[3] <= 0:
                self.shots.remove(sh)
        for group, pos_fn in ((self.allies, self._ally_pos), (self.foes, self._foe_pos)):
            for s in group:
                if lt >= s["die"] and id(s) not in self.boomed_ids:
                    self.boomed_ids.add(id(s))
                    p = pos_fn(s, s["die"])
                    self.particles.explosion(p.x, p.y, 1.0)      # (its boom is in the score)
                    self.shake = max(self.shake, 6)

    def _draw_corps(self, buf, lt) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        self.stars.draw(buf, lt * 30, lt * 2)
        station = self.img["station"]
        flicker = 1.0 if lt < 13.4 else (0.35 if int(lt * 9) % 3 == 0 else 0.8)
        _glow(buf, (W * 0.09, H * 0.24), 120, (255, 210, 120), 0.3 * flicker)
        _blit_c(buf, station, (W * 0.09, H * 0.24), flicker)
        for s in self.allies:
            if lt < s["die"]:
                _blit_c(buf, _rot(self.img[s["kind"]], -90, SHIP_SCALE[s["kind"]]), self._ally_pos(s, lt))
        for s in self.foes:
            if 3.0 < lt < s["die"]:
                _blit_c(buf, _rot(self.img["raider"], 90, SHIP_SCALE["raider"]), self._foe_pos(s, lt))
        if lt > 8.8:
            dp = self._dread_pos(lt)
            _glow(buf, dp, 180, (255, 60, 50), 0.35)
            _blit_c(buf, _rot(self.img["dread"], 90, SHIP_SCALE["dread"]), dp)
        for pos, vel, col, _life in self.shots:
            if col == "orb":
                _glow(buf, pos, 30, (110, 255, 120), 0.8)
                _blit_c(buf, self.img["big_orb"], pos)
            else:
                tail = pos - vel.normalize() * 18
                pygame.draw.line(buf, col, tail, pos, 3)

    # ---- VI: the Voyager -----------------------------------------------------------
    def _setup_voyager(self) -> None:
        self._planet("ice", 1800, seed=5)
        self.orb_back = False

    def _pod_pos(self, lt) -> Vector2:
        W = config.SCREEN_W
        ground = self._arc_y(W / 2)
        return Vector2(W / 2, -160).lerp(Vector2(W / 2, ground + 8), _ease((lt - 0.5) / 3.5))

    def _orb_pos(self, lt) -> Vector2:
        W = config.SCREEN_W
        target = Vector2(W / 2 + 290, self._arc_y(W / 2) - 80)
        start = Vector2(W + 40, target.y - 40)
        if lt < 11.0:
            return start.lerp(target, _k((lt - 10.0) / 1.0))
        return target + Vector2(900, -320) * (lt - 11.0)

    def _update_voyager(self, dt) -> None:
        lt, rng = self.lt, self.rng
        W = config.SCREEN_W
        if rng.random() < dt * 40:                               # snow
            self.particles.emit(rng.uniform(-100, W + 100), -10, rng.uniform(10, 40), rng.uniform(40, 90),
                                9.0, rng.uniform(1.5, 3), (230, 240, 255))
        if lt < 4.0 and lt > 0.5:
            p = self._pod_pos(lt)
            self.particles.emit(p.x + rng.uniform(-8, 8), p.y + 4, rng.uniform(-30, 30), rng.uniform(60, 160),
                                0.4, rng.uniform(3, 6), rng.choice([(255, 200, 100), (255, 140, 60)]), glow=True)
        if 4.0 <= lt < 4.06:
            p = self._pod_pos(4.0)
            self.shake = 8
            self.particles.burst(p.x, p.y, 40, 220, [(230, 240, 255), (180, 210, 240)], life=(0.4, 1.0))
        if lt >= 11.0 and not self.orb_back:                     # the sword sends the orb straight back
            self.orb_back = True
            p = self._orb_pos(11.0)
            self.particles.burst(p.x, p.y, 18, 200, [(140, 230, 255), (255, 255, 255)], life=(0.2, 0.5))
        if 11.0 < lt < 12.6:
            p = self._orb_pos(lt)
            self.particles.emit(p.x, p.y, 0, 0, 0.3, 4, (140, 230, 255), glow=True)

    def _draw_voyager(self, buf, lt) -> None:
        W = config.SCREEN_W
        self.stars.draw(buf, lt * 3, lt)
        c, R = self._horizon()
        planet = self._planet("ice", 1800, seed=5)
        buf.blit(planet, planet.get_rect(center=c))
        pod = self._pod_pos(lt)
        rk = self.img["rocket"]
        r = rk.get_rect(midbottom=(int(pod.x), int(pod.y)))
        if 0.5 < lt < 4.0 and int(lt * 20) % 2 == 0:            # the lit sprite is the rocket plus its flame
            fl = self.img["flame"]
            buf.blit(fl, fl.get_rect(midtop=r.midtop))
        else:
            buf.blit(rk, r)
        if lt > 8.4:                                             # the pilot steps out
            ground = self._arc_y(W / 2 + 190)
            pa = _k((lt - 8.4) / 0.8)
            if 10.85 <= lt < 11.25:
                img = self.img["pilot_swing"][min(3, int((lt - 10.85) / 0.1))]
            elif lt >= 11.25:
                img = self.img["pilot_sword"][int(lt * 6) % 4]
            else:
                img = self.img["pilot"]
            pp = (W / 2 + 190, ground + 6)
            _glow(buf, (pp[0], pp[1] - 70), 90, (110, 220, 255), 0.25 * pa)
            img = _alpha(img, pa)
            buf.blit(img, img.get_rect(midbottom=(int(pp[0]), int(pp[1]))))
        if 10.0 <= lt < 12.6:
            p = self._orb_pos(lt)
            if lt < 11.0:
                _glow(buf, p, 30, (110, 255, 120), 0.8)
                _blit_c(buf, self.img["big_orb"], p)
            else:
                _glow(buf, p, 34, (120, 220, 255), 0.9)
                _blit_c(buf, _tint(self.img["big_orb"], (120, 220, 255)), p)

    # ---- title + mission ---------------------------------------------------------
    def _draw_title(self, buf, lt) -> None:
        W, H = config.SCREEN_W, config.SCREEN_H
        speed = 900 * (1 - _ease(lt / 1.5)) + 20
        self.stars.draw(buf, self.total * speed * 0.2, self.total * 6)
        k = 2 + 4 * (1 - _ease(lt / 0.35))
        logo = _scaled(self.logo, k)
        _glow(buf, (W / 2, H / 2), 420, (255, 190, 110), 0.3 * _k(lt / 0.4))
        _blit_c(buf, logo, (W / 2, H / 2), _k(lt / 0.15))

    def _update_title(self, dt) -> None:
        if 0.35 <= self.lt < 0.35 + dt + 1e-6:
            self.flash, self.shake = 0.85, 24

    def _mission_rows(self) -> list[tuple[str, str, str]]:
        touch = getattr(self.game, "touch", None)
        t = touch is not None and touch.enabled
        return [
            ("rocket", "Reach your rocket",
             "tap BOARD when you're next to it" if t else "walk with A / D, jump with W, board with [E]"),
            ("station", "Fly to Haven Station and dock",
             "steer with the stick, tap DOCK" if t else "fly with W / A / D, dock with [E]"),
            ("key", "Find the Sun, Frost and Verdant Keys",
             "in ancient strongholds on desert, ice and forest worlds - follow the gold arrow"),
            ("boss", "Bring them home. Face the Warlord.",
             "Haven will help you - upgrade your ship at stations"),
        ]

    def _draw_card(self, buf, lt) -> None:
        W = config.SCREEN_W
        a = _k(lt / 0.6)
        self.stars.draw(buf, self.total * 4, self.total * 1.5)
        _blit_c(buf, self.logo, (W / 2, 86), a)
        box = pygame.Rect(0, 0, 860, 430)
        box.midtop = (W // 2, 160)
        shade = pygame.Surface(box.size, pygame.SRCALPHA)
        shade.fill((6, 12, 28, int(225 * a)))
        buf.blit(shade, box.topleft)
        pygame.draw.rect(buf, _col(GOLD, a), box, 2, border_radius=8)
        text(buf, "YOUR MISSION", (box.centerx, box.y + 18), 24, _col(GOLD, a), bold=True, anchor="midtop")
        icons = {"rocket": self.img["rocket"], "station": _scaled(self.img["station"], 1 / 3),
                 "key": self.img["keys"][0], "boss": self.img["boss"]}
        for i, (ic, title, sub) in enumerate(self._mission_rows()):
            ra = _k((lt - 0.3 - i * 0.25) / 0.4)
            y = box.y + 78 + i * 82
            icon = icons[ic]
            icon = _scaled(icon, 56 / max(icon.get_width(), icon.get_height()))
            pygame.draw.circle(buf, _col((24, 40, 70), ra), (box.x + 70, y + 30), 36)
            _blit_c(buf, icon, (box.x + 70, y + 30), ra)
            text(buf, f"{i + 1}.  {title}", (box.x + 128, y + 6), 22, _col((255, 240, 205), ra), bold=True)
            text(buf, sub, (box.x + 156, y + 40), 15, _col((170, 200, 235), ra))
        text(buf, "Your current objective is always shown at the top-left of the screen.",
             (box.centerx, box.bottom - 28), 14, _col((150, 165, 195), a), anchor="center")
        touch = getattr(self.game, "touch", None)
        begin = "Tap to begin" if touch is not None and touch.enabled else "Press Enter to begin"
        pa = a * (0.55 + 0.45 * math.sin(lt * 4))
        text(buf, begin, (W // 2, box.bottom + 40), 22, _col(GOLD, pa), bold=True, anchor="center")
