"""The Game object: owns the window, services and the scene stack."""
from __future__ import annotations

import os
import sys
import traceback

import pygame

from .. import config
from ..systems.achievements import AchievementTracker
from ..systems.quests import QuestManager
from ..ui.overlay import Banner, Dialogue, Toasts
from ..world.universe import Universe
from .assets import AssetManager
from .audio import Audio
from .events import EventBus
from .game_state import GameState
from .input import Input
from .music import Music
from .scene import SceneManager
from .settings import Settings


class Game:
    def __init__(self, headless: bool = False):
        # Pre-init the mixer BEFORE pygame.init() so SDL picks the right sample
        # rate and buffer size on all platforms (especially Linux PyInstaller builds
        # where the default buffer can be misdetected as 0).
        if not headless and not config.IS_ANDROID:
            try:
                pygame.mixer.pre_init(22050, -16, 2, 512)
            except Exception:
                pass
        if config.IS_ANDROID:
            # let the game handle the Back button (pause / back / close keyboard) instead of
            # Android closing the app
            os.environ.setdefault("SDL_ANDROID_TRAP_BACK_BUTTON", "1")
        pygame.init()
        pygame.display.set_caption(config.TITLE)
        self.headless = headless
        self.settings = Settings.load()
        self._display: pygame.Surface | None = None
        if config.IS_ANDROID and not headless:
            # Avoid pygame.SCALED/FULLSCREEN/vsync on Android SDL2 (can clash with
            # SDLActivity's SurfaceView/EGL context). Match the phone's exact aspect
            # ratio by adjusting logical SCREEN_W (keeping SCREEN_H=720) so there are
            # zero black bars, then scale-blit cleanly onto the native display surface.
            self._display = pygame.display.set_mode((0, 0))
            from . import android
            android.edge_to_edge()             # claim the notch area + immersive full screen
            dw, dh = self._display.get_size()
            if dw > 0 and dh > 0:
                config.SCREEN_W = self._canvas_width(dw, dh)
                from ..ui import hud
                hud.refresh_layout()
            self.screen = pygame.Surface((config.SCREEN_W, config.SCREEN_H))
        else:
            flags = (pygame.SCALED | pygame.RESIZABLE) if not headless else 0
            if self.settings.fullscreen and not headless:
                flags |= pygame.FULLSCREEN
            try:
                self.screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H), flags, vsync=1)
            except pygame.error:
                try:
                    self.screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H), flags)
                except pygame.error:
                    self.screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H))
        self.clock = pygame.time.Clock()
        self.assets = AssetManager()
        if not config.IS_ANDROID:
            self._set_icon()
        self.audio = Audio()
        self.music = Music(self.audio)
        self.events = EventBus()
        self.scenes = SceneManager(self)
        self.dialogue = Dialogue(self)
        self.toasts = Toasts(self.assets)
        self.banner = Banner()
        self.achievements = AchievementTracker(self)
        self.input = Input(self)
        from ..ui.touch import TouchOverlay
        self.touch = TouchOverlay(self)
        self.state: GameState | None = None
        self.universe: Universe | None = None
        self.quests: QuestManager | None = None
        self._space_scene = None
        self.net = None
        self._embedded_relay = None
        self.running = True
        self.hitstop = 0.0
        self.slow_t = 0.0
        self.apply_settings()
        if config.IS_ANDROID:
            # phones: render (or load from the cache) every track now, gently, while the title shows
            self.music.prewarm(["title", "surface", "space", "stronghold", "boss", "ending"])
        else:
            self.music.prewarm(["title", "surface", "space"])

    def _set_icon(self) -> None:
        try:
            path = "generated/ui/icon.png" if self.assets.exists("generated/ui/icon.png") else \
                "generated/items/shard_crystal.png"
            # Load the 256px icon and let the OS / pygame pick the best size
            img = self.assets.image(path)
            pygame.display.set_icon(img)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # settings
    @property
    def show_fps(self) -> bool:
        return self.settings.show_fps

    def apply_settings(self) -> None:
        s = self.settings
        self.audio.volume = s.master * s.sfx * 0.7
        self.music.volume = s.master * s.music * 0.8
        from ..ui import palette
        palette.set_colorblind(s.colorblind)
        if hasattr(self, "input"):
            self.input.rebuild_bindings()
        if hasattr(self, "touch"):
            self.touch.enabled = config.IS_ANDROID or config.FORCE_TOUCH or getattr(self, "force_touch", False)
            self.touch.calibrate()
            from ..ui import hud
            hud.TOUCH_UI = self.touch.enabled
            hud.refresh_layout()

    def _on_background(self) -> None:
        """The phone switched apps (or a call came in): let go of every button, save, and pause.
        Android may kill a backgrounded app, so the save matters."""
        self.touch.reset()
        top = self.scenes.top
        if self.state is None or top is None or getattr(top, "menu", False) or self.scenes.transitioning:
            return
        if self.state.hull > 0 and self.state.pilot_hp > 0 and type(top).__name__ != "BossScene":
            self.save()
        from ..scenes.menus import PauseScene
        self.scenes.push(PauseScene(self, allow_save=type(top).__name__ != "BossScene"))

    def haptic(self, ms: int) -> None:
        """A short vibration on phones (respects the Haptics setting)."""
        if hasattr(self, "touch") and self.touch.enabled:
            self.touch.buzz(ms)

    # ------------------------------------------------------------------
    # game feel
    def freeze(self, seconds: float) -> None:
        """Hit-stop: a tiny pause that sells big impacts."""
        self.hitstop = max(self.hitstop, seconds)

    def slowmo(self, seconds: float) -> None:
        self.slow_t = max(self.slow_t, seconds)

    def hint(self, hint_id: str, lines) -> bool:
        """Show a one-time contextual hint from the ship AI."""
        st = self.state
        if st is None or hint_id in st.hints_seen or not self.settings.show_hints:
            return False
        st.hints_seen.append(hint_id)
        if isinstance(lines, str):
            lines = [("ai", lines)]
        self.dialogue.say(lines)
        return True

    def toggle_fullscreen(self) -> None:
        if self.headless:
            return
        try:
            pygame.display.toggle_fullscreen()
            self.settings.fullscreen = not self.settings.fullscreen
            self.settings.save()
        except pygame.error:
            self.toasts.add("Fullscreen is not supported here", config.UI_WARN)

    # ------------------------------------------------------------------
    # campaign lifecycle
    def select_save(self, path) -> None:
        """Point saving/loading at a slot file."""
        config.SAVE_FILE = path

    def new_game(self, seed: int | None = None, difficulty: str = "normal", switch_scene: bool = True,
                 name: str = "", world: dict | None = None) -> None:
        from ..systems import world_settings
        state = GameState() if seed is None else GameState(seed=seed)
        state.difficulty = difficulty
        state.world_name = world_settings.clean_name(name)
        state.world = dict(world) if world else world_settings.defaults()
        state.credits = int(world_settings.value(state.world, "start_credits"))
        self._begin(state, switch_scene=switch_scene)
        self.quests.start()
        self.save()

    def new_game_plus(self) -> bool:
        old = GameState.load()
        if old is None or not old.forge_restored:
            return False
        self._begin(old.new_game_plus())
        self.quests.start()
        self.banner.show(f"NEW GAME+ {self.state.ng_plus}", "A new galaxy. Stronger foes. Your gear came with you.", 4.5)
        return True

    def continue_game(self, switch_scene: bool = True) -> bool:
        state = GameState.load()
        if state is None:
            return False
        self._begin(state, switch_scene=switch_scene)
        if switch_scene:
            self.toasts.add("Game loaded", config.UI_GOOD)
        return True

    def enter_world(self) -> None:
        """Switch into the loaded world at its saved location (after ``_begin(..., switch_scene=False)``)."""
        if self.state is not None:
            self._enter_location(self.state)

    def _begin(self, state: GameState, switch_scene: bool = True) -> None:
        from ..scenes.space import SpaceScene
        self.events = EventBus()
        self.state = state
        bonus = state.ng_plus * config.NG_PLUS_DANGER - (0.5 if state.ending == "destroy" else 0.0)
        self.universe = Universe(state.seed, state.destroyed, bonus, earth=state.ending == "rebuild")
        self.quests = QuestManager(self)
        from ..systems import corps_career, saga
        corps_career.install(self)
        self.dialogue.queue.clear()
        self._space_scene = SpaceScene(self)
        saga.install(self)
        if self.quests.cid == "boss" and state.boss_defeated:
            self.quests._on_boss()          # saved during the Act II intro: resume in Act II
        loc = state.location
        if loc.get("kind") != "surface":
            body = self.universe.find_body(loc.get("near", "")) if loc.get("near") else None
            if body is not None:
                self._space_scene.launch_from(body, quiet=True)
            else:
                self._space_scene.place_ship(pygame.Vector2(loc.get("x", 0), loc.get("y", 0)))
        if switch_scene:
            self._enter_location(state)

    def _enter_location(self, state: GameState) -> None:
        from ..scenes.surface import SurfaceScene
        if self.quests.cid == "boss" and not state.boss_defeated:
            from ..scenes.boss import BossScene
            self.scenes.switch(BossScene(self))
            return
        loc = state.location
        if loc.get("kind") == "surface":
            planet = self.universe.find_body(loc.get("planet", "0,0:0")) or self.universe.find_body("0,0:0")
            self.scenes.switch(SurfaceScene(self, planet))
        else:
            self.scenes.switch(self._space_scene)

    @property
    def space(self):
        return self._space_scene

    def _welcome_payload(self) -> dict:
        return {
            "seed": self.state.seed,
            "chapter": self.state.chapter,
            "keys": sorted(self.state.relics),
            "shards": sorted(self.state.shards),
            "boss_defeated": self.state.boss_defeated,
            "destroyed": list(self.state.destroyed),
            "ending": self.state.ending,
            "ng_plus": self.state.ng_plus,
            "world_name": self.state.display_name,
            "world": dict(self.state.world),
            "version": _game_version(),
        }

    def _enter_remote_galaxy(self, client, label: str) -> None:
        from ..net import NetSync
        w = client.welcome
        seed = int(w["seed"])
        # A co-op guest keeps their own wallet/upgrades for this host world in a separate
        # file, so joining never overwrites one of their three save slots.
        path = config.SAVE_FILE.parent / f"coop_{seed}.json"
        st = GameState.load(path) or GameState(seed=seed)
        st.seed = seed
        st.chapter = max(st.chapter, 2, int(w.get("chapter", 2)))   # join in space ready to fly with host
        for k in w.get("keys", ()):
            st.mark("relics", k)
        for k in w.get("shards", ()):
            st.mark("shards", k)
        st.boss_defeated = st.boss_defeated or bool(w.get("boss_defeated", False))
        st.destroyed = list(w.get("destroyed", ()))
        st.ending = w.get("ending") or st.ending
        st.ng_plus = int(w.get("ng_plus", 0))
        st.world_name = str(w.get("world_name", ""))[:40]
        st.world = dict(w.get("world") or {})
        st.location = {"kind": "space", "near": "0,0:st"}
        self.select_save(path)
        self._begin(st)
        self.net = NetSync(self, client)
        where = st.world_name or label
        self.toasts.add(f"Connected to {where}", config.UI_GOOD, 3.0)
        hv = w.get("version")
        if hv and hv != _game_version():
            self.toasts.add(f"Host runs v{hv}, you run v{_game_version()} - expect glitches", config.UI_WARN, 5.0)

    def host_multiplayer(self, port: int = 50556, name: str = "Voyager-1") -> int:
        """Open the current (or a fresh) galaxy as a LAN/Direct-IP co-op host."""
        from ..net import NetHost, NetSync
        self.stop_multiplayer()
        if self.state is None:
            raise RuntimeError("Choose a world to host first")
        host = NetHost(host_name=name, port=port, max_players=self._max_players())
        host.world = self.state.display_name
        host.welcome_fn = self._welcome_payload
        bound = host.start()
        self.net = NetSync(self, host)
        return bound

    def host_relay(self, relay_host: str, relay_port: int = 50557, name: str = "Voyager-1") -> str:
        """Host the current (or a fresh) galaxy through a Room-Code relay server.

        If ``relay_host`` is localhost and no external relay is running, starts
        an embedded relay server automatically so Room Codes work out of the box.
        """
        from ..net import NetSync, RelayHost, RelayServer
        self.stop_multiplayer()
        if self.state is None:
            raise RuntimeError("Choose a world to host first")
        host = RelayHost(relay_host, relay_port, host_name=name, max_players=self._max_players())
        host.welcome_fn = self._welcome_payload
        try:
            code = host.start()
        except OSError:
            if relay_host not in ("127.0.0.1", "localhost", "0.0.0.0"):
                raise
            srv = RelayServer("0.0.0.0", port=relay_port)
            srv.start()
            self._embedded_relay = srv
            host = RelayHost("127.0.0.1", srv.port, host_name=name, max_players=self._max_players())
            host.welcome_fn = self._welcome_payload
            code = host.start()
        self.net = NetSync(self, host)
        return code

    def _max_players(self) -> int:
        from ..systems import world_settings
        return int(world_settings.value(self.state.world if self.state else None, "max_players"))

    def join_multiplayer(self, host_ip: str, port: int = 50556, name: str = "Voyager") -> None:
        """Connect to a co-op host via IP:port and enter their seeded galaxy."""
        from ..net import NetClient
        self.stop_multiplayer()
        client = NetClient(host_ip, port=port, name=name)
        client.connect()
        self._enter_remote_galaxy(client, f"{host_ip}:{port}")

    def join_relay(self, relay_host: str, relay_port: int = 50557, code: str = "", name: str = "Voyager") -> None:
        """Connect to a co-op host via a 6-character Room Code on a relay server."""
        from ..net import RelayClient
        self.stop_multiplayer()
        client = RelayClient(relay_host, relay_port, code=code, name=name)
        client.connect()
        self._enter_remote_galaxy(client, f"Room {client.code}")

    def stop_multiplayer(self) -> None:
        from . import android
        android.multicast(False)
        if self.net is not None:
            self.net.stop()
            self.net = None
        if self._embedded_relay is not None:
            self._embedded_relay.stop()
            self._embedded_relay = None

    def land(self, planet) -> None:
        from ..scenes.surface import SurfaceScene
        self.state.location = {"kind": "surface", "planet": planet.id}
        new = planet.id not in self.state.landed_planets
        self.state.mark("landed_planets", planet.id)
        self.state.mark("biomes_visited", planet.biome_id)
        self.events.emit("planet_landed", planet_id=planet.id, new=new)
        self.save()
        self.scenes.switch(SurfaceScene(self, planet))

    def launch(self, planet) -> None:
        self.state.location = {"kind": "space", "near": planet.id}
        self._space_scene.launch_from(planet)
        self.scenes.switch(self._space_scene)
        self.events.emit("launched", planet_id=planet.id)

    def start_boss_sequence(self) -> None:
        from ..scenes.boss import BossScene
        from ..scenes.cutscene import CutsceneScene
        self.save()
        self.scenes.switch(CutsceneScene(self, next_scene=lambda: BossScene(self)), force=True)

    def return_to_space_after_boss(self) -> None:
        from ..scenes.act_two import ActTwoScene
        self.state.boss_defeated = True     # quitting mid-cutscene must not mean a rematch
        self.state.location = {"kind": "space", "near": "0,0:st"}
        self.save()
        self.scenes.switch(ActTwoScene(self, on_done=self._after_boss), force=True)

    def _after_boss(self) -> None:
        home = self.universe.find_body("0,0:st")
        self._space_scene.launch_from(home, quiet=True)
        self.scenes.switch(self._space_scene, force=True)
        self.events.emit("boss_defeated")
        self.save()

    def start_ending(self, ending: str = "rebuild") -> None:
        from ..scenes.ending import EndingScene
        self.save()
        self.scenes.switch(EndingScene(self, ending), force=True)

    def finish_ending(self, ending: str = "rebuild") -> None:
        """Called when the ending's credits finish: back to Haven, free roam."""
        self.events.emit("forge_restored", ending=ending)
        if ending == "rebuild":
            self.universe.earth = True
            self.universe.rebuild_home()
        else:
            self.universe.danger_bonus -= 0.5
            self.universe._cache.clear()
        self._space_scene._refresh_sectors(force=True)
        home = self.universe.find_body("0,0:forge") or self.universe.find_body("0,0:st")
        self._space_scene.launch_from(home, quiet=True)
        self.scenes.switch(self._space_scene, force=True)
        self.save()

    def game_over(self, reason: str) -> None:
        from ..scenes.menus import GameOverScene
        self.audio.loop("thrust", False)
        self.scenes.switch(GameOverScene(self, reason), force=True)

    def save(self) -> None:
        if not self.state:
            return
        for scene in self.scenes.stack:
            if hasattr(scene, "save_location"):
                scene.save_location()
        self.state.destroyed = sorted(self.universe.destroyed)[-4000:]
        try:
            self.state.save()
        except OSError as exc:
            self.toasts.add(f"Save failed: {exc}", config.UI_DANGER)

    def shake(self, amount: float) -> None:
        if amount >= 4 and hasattr(self, "touch") and self.touch.active:
            # phones feel the impact too: bigger hits buzz longer, never more than ~12 times a second
            now = pygame.time.get_ticks()
            if now - getattr(self, "_buzz_at", -1000) > 80:
                self._buzz_at = now
                self.haptic(int(min(45, 8 + amount * 1.5)))
        amount *= self.settings.shake
        top = self.scenes.top
        cam = getattr(top, "camera", None)
        if cam is not None and amount > 0:
            cam.shake = max(cam.shake, amount)

    def _music_for_stack(self) -> str | None:
        for scene in reversed(self.scenes.stack):
            m = getattr(scene, "music", None)
            if m is not None:
                return None if m == "silence" else m
        return None

    # ------------------------------------------------------------------
    def run(self) -> None:
        from ..scenes.menus import TitleScene
        self.scenes.switch(TitleScene(self), fade=False)
        errors = 0
        while self.running:
            dt = min(self.clock.tick(config.FPS) / 1000.0, config.MAX_DT)
            try:
                self.step(dt)
                errors = max(0, errors - 1)
            except Exception:              # last line of defence: log it, recover, keep playing
                errors += 5
                self._recover(errors)
        self.settings.save()
        self.stop_multiplayer()
        self.audio.stop_all()
        pygame.quit()

    def _recover(self, errors: int) -> None:
        """Write the traceback to saves/crash.log and get the player back to something playable."""
        import traceback
        from datetime import datetime
        try:
            log = config.SAVE_FILE.parent / "crash.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S}  scene={type(self.scenes.top).__name__}\n")
                f.write(traceback.format_exc())
        except Exception:
            pass
        try:
            if errors < 40:
                if errors <= 5:
                    self.toasts.add("Recovered from an error (details in saves/crash.log)", (255, 160, 120), 3)
                return
            # the same error every frame: leave that scene for a safe one
            if self.state is not None and self.scenes.top is not self.space:
                self.scenes.switch(self.space, fade=False, force=True)
                self.toasts.add("Something broke there - you're back in your ship", (255, 160, 120), 4)
            else:
                from ..scenes.menus import TitleScene
                self.scenes.switch(TitleScene(self), fade=False, force=True)
        except Exception:
            pass

    @staticmethod
    def _canvas_width(dw: int, dh: int) -> int:
        """The canvas is always 720 tall; its width follows the phone's shape so the picture fills it."""
        return max(1280, min(1920, (int(round(config.SCREEN_H * dw / dh)) // 2) * 2))

    def _sync_display(self) -> None:
        """Phones: when the window changes size (Android finishing hiding the status bar, the notch
        area becoming ours, a rotation) re-fit the canvas so there are never black bars."""
        try:
            ws = pygame.display.get_window_size()
        except (pygame.error, AttributeError):
            return
        if not ws[0] or not ws[1] or ws == self._display.get_size():
            return
        surf = pygame.display.get_surface()
        if surf is None or surf.get_size() != ws:
            try:
                surf = pygame.display.set_mode(ws)
            except pygame.error:
                return
        self._display = surf
        w = self._canvas_width(*ws)
        if w != config.SCREEN_W:
            config.SCREEN_W = w
            self.screen = pygame.Surface((config.SCREEN_W, config.SCREEN_H))
            from ..ui import hud
            hud.refresh_layout()
            for scene in self.scenes.stack:          # scenes rebuild anything painted at the old width
                hook = getattr(scene, "on_canvas_resize", None)
                if hook is not None:
                    hook()
        self.touch.calibrate(ws)
        self.touch.reset()

    def _viewport(self) -> tuple[int, int, int, int]:
        if self._display is None:
            return 0, 0, config.SCREEN_W, config.SCREEN_H
        dw, dh = self._display.get_size()
        if abs(dw / dh - config.SCREEN_W / config.SCREEN_H) < 0.02:
            return 0, 0, dw, dh                       # same shape: fill it exactly, no hairline bars
        scale = min(dw / config.SCREEN_W, dh / config.SCREEN_H)
        vw, vh = max(1, int(config.SCREEN_W * scale)), max(1, int(config.SCREEN_H * scale))
        return (dw - vw) // 2, (dh - vh) // 2, vw, vh

    def pos_to_canvas(self, px: float, py: float) -> tuple[int, int]:
        if self._display is None:
            return int(px), int(py)
        vx, vy, vw, vh = self._viewport()
        cx = int((px - vx) * config.SCREEN_W / vw)
        cy = int((py - vy) * config.SCREEN_H / vh)
        return max(0, min(config.SCREEN_W - 1, cx)), max(0, min(config.SCREEN_H - 1, cy))

    def norm_to_canvas(self, nx: float, ny: float) -> tuple[float, float]:
        if self._display is None:
            return nx * config.SCREEN_W, ny * config.SCREEN_H
        dw, dh = self._display.get_size()
        vx, vy, vw, vh = self._viewport()
        return (nx * dw - vx) * config.SCREEN_W / vw, (ny * dh - vy) * config.SCREEN_H / vh

    def _expand(self, events):
        for event in events:
            # Touch events are consumed by the overlay and turned into KEYDOWN/UP
            if event.type in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION):
                self.touch.handle_event(event)
                continue
            if event.type in (pygame.KEYDOWN, pygame.KEYUP) and event.key == getattr(pygame, "K_AC_BACK", -1):
                event = pygame.event.Event(event.type, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0)
            if event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL) \
                    and getattr(event, "touch", False) and self.touch.active:
                # SDL also turns every tap into a mouse click. Menus use those clicks; gameplay
                # must not (a thumb on the stick was firing the guns), nor may a tap the
                # overlay already used (the BACK pill) click whatever lies under it.
                if self.touch.profile() in ("space", "foot", "room") or self.touch.eat_mouse:
                    if event.type == pygame.MOUSEBUTTONUP:
                        self.touch.eat_mouse = False
                    continue
            if self._display is not None and event.type in (
                    pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                d = dict(event.dict)
                d["pos"] = self.pos_to_canvas(*event.pos)
                event = pygame.event.Event(event.type, d)
            if pygame.JOYAXISMOTION <= event.type <= pygame.JOYDEVICEREMOVED:
                yield from self.input.translate(event)
            else:
                ev = self.input.remap(event)
                if ev is not None:
                    yield ev

    def step(self, dt: float, events=None) -> None:
        if self._display is not None and config.IS_ANDROID:
            self._sync_display()
        for event in self._expand(pygame.event.get() if events is None else events):
            if event.type == pygame.QUIT:
                if self.state and self.state.hull > 0 and self.state.pilot_hp > 0:
                    self.save()
                self.running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN and self.dialogue.active:
                self.dialogue.advance()
                continue
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.dialogue.active \
                    and not getattr(event, "touch", False):      # taps are handled by the touch overlay
                self.dialogue.advance()
                continue
            elif event.type in (getattr(pygame, "APP_WILLENTERBACKGROUND", -1), getattr(pygame, "WINDOWFOCUSLOST", -2)) \
                    and self.touch.enabled:
                self._on_background()
                continue
            elif event.type in (getattr(pygame, "APP_DIDENTERFOREGROUND", -3), getattr(pygame, "WINDOWFOCUSGAINED", -4)) \
                    and config.IS_ANDROID:
                from . import android
                android.edge_to_edge()             # Android drops immersive mode while we're away
                continue
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F3:
                self.settings.show_fps = not self.settings.show_fps
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
                self.toggle_fullscreen()
                continue
            self.scenes.handle_event(event)
        real_dt = dt
        if self.hitstop > 0:
            self.hitstop -= dt
            dt = 0.0
        elif self.slow_t > 0:
            self.slow_t -= dt
            dt *= 0.3
        top = self.scenes.top
        if self.state and getattr(top, "advances_time", False) and not self.scenes.transitioning:
            self.state.world_time += dt
        if self.state and top is not None and not getattr(top, "menu", False):
            self.state.play_time += real_dt
            self.achievements.update(real_dt)
        self.scenes.update(dt)
        top = self.scenes.top
        if top is not getattr(self, "_touch_top", None):   # never carry a held button into a new scene
            self._touch_top = top
            self.touch.reset()
        self.touch.update(real_dt)
        if self.net is not None:
            self.net.update(real_dt)
        self.music.play(self._music_for_stack())
        self.music.update(real_dt)
        self.dialogue.update(real_dt)
        self.toasts.update(real_dt)
        self.banner.update(real_dt)
        from ..ui import hud
        hud.TAP_ZONES.clear()                       # the HUD re-registers what can be tapped as it draws
        if hud.TOUCH_UI != self.touch.active:
            hud.TOUCH_UI = self.touch.active
            hud.refresh_layout()
        if self.touch.active:
            left, right = self.touch.reserved()
            btns = self.touch.buttons()
            hud.TOUCH.update(top=self.touch.top_bar_bottom(), left=left, right=right,
                             cluster_top=int(min((b.y - b.r for b in btns), default=0)))
        else:
            hud.TOUCH.update(top=0, left=0, right=0, cluster_top=0)
        self.scenes.draw(self.screen)
        in_menu = bool(getattr(self.scenes.top, "menu", False))
        if not in_menu:                     # title cards never cover a menu
            self.banner.draw(self.screen)
        self.toasts.draw(self.screen, in_menu)
        self.dialogue.draw(self.screen)
        # Touch overlay drawn on top of everything except the FPS counter
        self.touch.draw(self.screen)
        if self.show_fps:
            from ..ui.text import text
            text(self.screen, f"{self.clock.get_fps():.0f} fps", (config.SCREEN_W - 8, config.SCREEN_H - 8),
                 14, anchor="bottomright")
        if self._display is not None:
            dw, dh = self._display.get_size()
            if (dw, dh) == (config.SCREEN_W, config.SCREEN_H):
                self._display.blit(self.screen, (0, 0))
            else:
                vx, vy, vw, vh = self._viewport()
                if (vw, vh) != (dw, dh):
                    self._display.fill((0, 0, 0))
                if getattr(self, "_direct_scale", True):
                    try:   # scale straight into the screen: no extra full-screen copy every frame
                        dest = self._display if (vw, vh) == (dw, dh) else \
                            self._display.subsurface((vx, vy, vw, vh))
                        pygame.transform.scale(self.screen, (vw, vh), dest)
                    except (ValueError, pygame.error):
                        self._direct_scale = False          # e.g. a 16-bit phone screen: copy instead
                if not getattr(self, "_direct_scale", True):
                    self._display.blit(pygame.transform.scale(self.screen, (vw, vh)), (vx, vy))
        pygame.display.flip()
        if config.IS_ANDROID and not getattr(self, "_splash_hidden", False):
            self._splash_hidden = True
            try:
                from android.loadingscreen import hide_loading_screen
                hide_loading_screen()
            except Exception:
                pass


def _show_crash_screen(tb_text: str) -> None:
    """On Android, display fatal startup errors on screen instead of exiting silently."""
    try:
        from ..ui import pixelfont
        surf = pygame.display.get_surface()
        if surf is None:
            pygame.init()
            surf = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H))
        lines = ["STELLAR FORGE STARTUP ERROR (tap to close):", ""] + tb_text.splitlines()[-24:]
        for _ in range(200):
            for ev in pygame.event.get():
                if ev.type in (pygame.QUIT, pygame.FINGERDOWN, pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                    return
            surf.fill((20, 6, 10))
            y = 24
            for ln in lines:
                pixelfont.draw(surf, ln[:78], (20, y), 2, (255, 210, 210))
                y += 22
            pygame.display.flip()
            pygame.time.wait(100)
    except Exception:
        pass


def main() -> None:
    try:
        Game().run()
    except KeyboardInterrupt:
        pass
    except Exception:
        tb = traceback.format_exc()
        print(tb)
        try:
            config.SAVE_DIR.mkdir(parents=True, exist_ok=True)
            with open(config.SAVE_DIR / "crash.log", "a", encoding="utf-8") as f:
                f.write("\n--- FATAL ---\n" + tb)
        except Exception:
            pass
        if config.IS_ANDROID:
            _show_crash_screen(tb)
        sys.exit(1)


def _game_version() -> str:
    try:
        from .. import __version__
        return str(__version__)
    except Exception:
        return "?"
