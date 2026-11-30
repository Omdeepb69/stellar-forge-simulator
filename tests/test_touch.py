"""Phone touch controls: layouts, sizes, steering, the HUD around them, and the bugs they fixed."""
import os

import pygame
import pytest

from conftest import run


def _make_game():
    """A game sitting in space with touch controls on."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    pygame.init()
    pygame.display.set_mode((1280, 720))
    from stellar_forge.core.game import Game
    game = Game(headless=True)
    game.new_game(seed=1)
    game.scenes._pending = None
    game.scenes.stack = [game.space]
    game.space.on_enter()
    game.dialogue.queue.clear()
    game.force_touch = True              # (tests only: on a real PC touch can never switch on)
    game.apply_settings()
    pygame.event.clear()
    return game


def _finger(kind, x, y, fid=1):
    from stellar_forge import config
    return pygame.event.Event(kind, x=x / config.SCREEN_W, y=y / config.SCREEN_H, finger_id=fid,
                              dx=0.0, dy=0.0, pressure=1.0)


def _btn(game, bid):
    return next(b for b in game.touch.buttons() if b.bid == bid)


def _touch_game(game):
    pygame.event.clear()                 # keys posted by earlier tests must not leak in
    game.force_touch = True              # (tests only: on a real PC touch can never switch on)
    game.apply_settings()
    return game


class TestSpace:
    def test_fire_button_holds_and_releases(self):
        game = _make_game()
        b = _btn(game, "fire")
        assert game.touch.handle_event(_finger(pygame.FINGERDOWN, b.x, b.y, 2)) is True
        assert pygame.K_SPACE in game.touch.held
        game.touch.handle_event(_finger(pygame.FINGERUP, b.x, b.y, 2))
        assert pygame.K_SPACE not in game.touch.held

    def test_context_button_only_when_it_can_be_used(self):
        game = _make_game()
        sp = game.space
        sp.dock_target = sp.land_target = None
        ids = {b.bid for b in game.touch.buttons()}
        assert "ctx" not in ids and {"fire", "brake"} <= ids
        sp.dock_target = object()
        ctx = _btn(game, "ctx")
        assert ctx.key == pygame.K_e and ctx.label == "DOCK" and ctx.hi
        sp.dock_target, sp.land_target = None, object()
        ctx = _btn(game, "ctx")
        assert ctx.key == pygame.K_l and ctx.label == "LAND"

    def test_weapon_button_only_with_two_guns(self):
        game = _make_game()
        game.state.weapons = ["blaster"]
        assert "weapon" not in {b.bid for b in game.touch.buttons()}
        game.state.weapons = ["blaster", "spread"]
        assert _btn(game, "weapon").key == pygame.K_q

    def test_stick_points_the_ship_where_you_point(self):
        game = _make_game()
        sp = game.space
        sp.ship.angle = 0.0                             # nose up
        hx, hy = game.touch.stick_home()
        R = game.touch.mm("stick")
        game.touch.handle_event(_finger(pygame.FINGERDOWN, hx, hy, 3))
        game.touch.handle_event(_finger(pygame.FINGERMOTION, hx + R * 0.9, hy, 3))   # point right
        assert game.touch.steer is not None and not (game.touch.held & {pygame.K_a, pygame.K_d})
        c = sp.controls()
        assert c.turn > 0 and not c.thrust            # turning right first...
        sp.ship.angle = 88.0
        c = sp.controls()
        assert c.thrust and not c.boost                 # ...then thrusts once lined up
        game.touch.handle_event(_finger(pygame.FINGERMOTION, hx + R * 1.3, hy, 3))   # past the ring
        assert sp.controls().boost
        game.touch.handle_event(_finger(pygame.FINGERUP, hx + R * 1.3, hy, 3))
        assert game.touch.steer is None

    def test_classic_steering_uses_keys(self):
        game = _make_game()
        game.settings.touch_steer = "classic"
        hx, hy = game.touch.stick_home()
        R = game.touch.mm("stick")
        game.touch.handle_event(_finger(pygame.FINGERDOWN, hx, hy, 3))
        game.touch.handle_event(_finger(pygame.FINGERMOTION, hx + R * 0.8, hy - R * 0.8, 3))
        assert {pygame.K_d, pygame.K_w} <= game.touch.held and game.touch.steer is None
        game.touch.handle_event(_finger(pygame.FINGERUP, hx, hy, 3))
        assert not game.touch.held & {pygame.K_d, pygame.K_w}

    def test_taps_never_fire_the_guns(self):
        """SDL turns a tap into a mouse click too; in gameplay that click must not shoot."""
        game = _make_game()
        hx, hy = game.touch.stick_home()
        ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(int(hx), int(hy)), touch=True)
        assert list(game._expand([ev])) == []
        assert not game.space.controls().fire

    def test_pinch_zooms_the_camera(self):
        game = _make_game()
        sp = game.space
        sp.set_camera(1)
        cx, cy = 640, 300
        t = game.touch
        t.handle_event(_finger(pygame.FINGERDOWN, cx - 40, cy, 5))
        t.handle_event(_finger(pygame.FINGERDOWN, cx + 40, cy, 6))
        t.handle_event(_finger(pygame.FINGERMOTION, cx - 120, cy, 5))
        t.handle_event(_finger(pygame.FINGERMOTION, cx + 120, cy, 6))
        game.step(0.016)
        assert sp.cam_mode == 0                      # fingers apart: closer

    def test_back_key_pauses(self):
        game = _make_game()
        ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_AC_BACK, mod=0, unicode="", scancode=0)
        game.step(0.016, [ev])
        game.step(0.016)
        assert type(game.scenes.top).__name__ == "PauseScene"

    def test_only_a_pause_button_up_top(self):
        game = _make_game()
        assert [lbl for _k, lbl, _r in game.touch.top_pills()] == ["II"]

    def test_tapping_the_radar_opens_the_map(self):
        game = _make_game()
        game.screen = pygame.Surface((1280, 720))
        game.step(0.016)
        from stellar_forge.ui import hud
        r = hud.TAP_ZONES["radar"]
        game.touch.handle_event(_finger(pygame.FINGERDOWN, r.centerx, r.centery, 7))
        game.step(0.016)
        game.step(0.016)
        assert type(game.scenes.top).__name__ == "MapScene"

    def test_tapping_the_objective_opens_the_logbook(self):
        game = _make_game()
        game.screen = pygame.Surface((1280, 720))
        game.step(0.016)
        from stellar_forge.ui import hud
        r = hud.TAP_ZONES["objective"]
        game.touch.handle_event(_finger(pygame.FINGERDOWN, r.centerx, r.centery, 7))
        game.step(0.016)
        game.step(0.016)
        assert type(game.scenes.top).__name__ == "LogbookScene"

    def test_tap_a_planet_to_target_then_again_for_autopilot(self):
        game = _make_game()
        sp = game.space
        body = next(b for sec in sp.sectors for b in sec.planets)
        sp.camera.pos = pygame.Vector2(body.pos(sp.t))          # it sits in the middle of the screen
        x, y = sp.camera.to_screen(body.pos(sp.t))
        for fid in (11, 12):
            game.touch.handle_event(_finger(pygame.FINGERDOWN, x, y, fid))
            game.touch.handle_event(_finger(pygame.FINGERUP, x, y, fid))
            if fid == 11:
                assert sp.target is body and sp.autopilot is None
        assert sp.autopilot is not None and sp.autopilot[0] == body.name

    def test_a_pinch_is_never_a_tap(self):
        game = _make_game()
        sp = game.space
        sp.target = None
        body = next(b for sec in sp.sectors for b in sec.planets)
        sp.camera.pos = pygame.Vector2(body.pos(sp.t))          # it sits in the middle of the screen
        x, y = sp.camera.to_screen(body.pos(sp.t))
        t = game.touch
        t.handle_event(_finger(pygame.FINGERDOWN, x, y, 5))
        t.handle_event(_finger(pygame.FINGERDOWN, x + 200, y, 6))
        t.handle_event(_finger(pygame.FINGERUP, x + 200, y, 6))
        t.handle_event(_finger(pygame.FINGERUP, x, y, 5))
        assert sp.target is None


@pytest.mark.parametrize("width", [1280, 1600])
def test_controls_never_overlap_each_other_or_the_hud(width, monkeypatch):
    from stellar_forge import config
    from stellar_forge.ui import hud
    monkeypatch.setattr(config, "SCREEN_W", width)
    game = _make_game()
    hud.refresh_layout()
    game.state.weapons = ["blaster", "spread"]
    monkeypatch.setattr(game.touch, "_context", lambda: (pygame.K_e, "DOCK"))   # every button showing
    game.screen = pygame.Surface((config.SCREEN_W, config.SCREEN_H))
    game.step(0.016)
    btns = game.touch.buttons()
    for i, a in enumerate(btns):                    # on screen, and apart from each other
        assert a.r <= a.x <= config.SCREEN_W - a.r and a.r <= a.y <= config.SCREEN_H - a.r
        for b in btns[i + 1:]:
            assert (a.x - b.x) ** 2 + (a.y - b.y) ** 2 > (a.r + b.r) ** 2
    cluster_top = min(b.y - b.r for b in btns)
    assert hud.LAYOUT["right_bottom"] < cluster_top   # the radar moved clear of the buttons
    pills = game.touch.top_pills()
    assert all(hud.CENTER_X0 <= r.left and r.right <= hud.CENTER_X1 for _k, _l, r in pills)
    # a 12 mm fire button: big enough for a thumb, not huge
    assert 5.0 <= _btn(game, "fire").r / game.touch.ppm <= 7.5


def test_left_handed_mirrors_the_layout():
    game = _make_game()
    from stellar_forge import config
    right = _btn(game, "fire").x
    game.settings.touch_left_handed = True
    left = _btn(game, "fire").x
    assert right > config.SCREEN_W / 2 > left
    assert game.touch.stick_home()[0] > config.SCREEN_W / 2


class TestOnFoot:
    def test_stick_walks_but_never_jumps(self, game):
        t = _touch_game(game)
        assert t.touch.profile() == "foot"
        hx, hy = t.touch.stick_home()
        R = t.touch.mm("stick")
        t.touch.handle_event(_finger(pygame.FINGERDOWN, hx, hy, 1))
        t.touch.handle_event(_finger(pygame.FINGERMOTION, hx + R * 0.6, hy - R * 0.9, 1))   # up-right
        assert pygame.K_d in t.touch.held and pygame.K_w not in t.touch.held

    def test_jump_gun_strike_buttons(self, game):
        t = _touch_game(game).touch
        ids = {b.bid: b for b in t.buttons()}
        assert {"strike", "jump", "gun"} <= set(ids)
        assert ids["jump"].key == pygame.K_w and ids["gun"].key == pygame.K_f and ids["strike"].key == pygame.K_SPACE
        j = ids["jump"]
        t.handle_event(_finger(pygame.FINGERDOWN, j.x, j.y, 4))
        assert pygame.K_w in t.held                   # held: the jetpack keeps burning
        t.handle_event(_finger(pygame.FINGERUP, j.x, j.y, 4))
        assert pygame.K_w not in t.held

    def test_tapping_your_vitals_heals(self, game):
        _touch_game(game)
        st = game.state
        st.medkits, st.pilot_hp = 2, st.max_pilot_hp * 0.5
        game.screen = pygame.Surface((1280, 720))
        game.step(0.016)
        assert "heal" not in {b.bid for b in game.touch.buttons()}     # no separate button: the HUD is it
        from stellar_forge.ui import hud
        zone = hud.TAP_ZONES["heal"]
        game.touch.handle_event(_finger(pygame.FINGERDOWN, zone.centerx, zone.centery, 8))
        for _ in range(3):
            game.step(0.016)                     # (reads the event queue the overlay posts to)
        assert st.medkits == 1

    def test_context_button_follows_the_prompt(self, game):
        t = _touch_game(game).touch
        game.scenes.top.prompt = ("[E] Descend into the caves", (255, 255, 255))
        ctx = next(b for b in t.buttons() if b.bid == "ctx")
        assert ctx.key == pygame.K_e and ctx.label == "DESCEND"

    def test_dialogue_tap_advances_exactly_one_line(self, game):
        _touch_game(game)
        game.dialogue.queue.clear()
        game.dialogue.say([("ai", "one"), ("ai", "two"), ("ai", "three")])
        game.dialogue.chars = 99
        x, y = 640, 650
        evs = [_finger(pygame.FINGERDOWN, x, y, 9),
               pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(x, y), touch=True)]
        game.step(0.016, evs)
        assert [m for _s, m in game.dialogue.queue] == ["two", "three"]

    def test_held_buttons_released_when_the_scene_changes(self, game):
        t = _touch_game(game).touch
        s = next(b for b in t.buttons() if b.bid == "strike")
        t.handle_event(_finger(pygame.FINGERDOWN, s.x, s.y, 4))
        assert pygame.K_SPACE in t.held
        from stellar_forge.scenes.menus import PauseScene
        game.scenes.push(PauseScene(game))
        run(game, 0.05)
        assert not t.held


def test_menus_get_a_back_pill_and_taps_dont_click_through(game):
    t = _touch_game(game).touch
    from stellar_forge.scenes.menus import PauseScene
    game.scenes.push(PauseScene(game))
    run(game, 0.05)
    assert t.profile() == "menu" and t._show_back_pill()
    r = t._back_rect()
    evs = [_finger(pygame.FINGERDOWN, r.centerx, r.centery, 2),
           pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center, touch=True)]
    game.step(0.016, evs)
    assert t.eat_mouse                                  # the click under the pill is swallowed
    for _ in range(3):
        game.step(0.016)
    assert type(game.scenes.top).__name__ != "PauseScene"


def test_touch_text_names_buttons_not_keys():
    from stellar_forge.ui.touchtext import touchify
    assert touchify("Walk to your rocket and press [E] to board it") == \
        "Walk to your rocket and tap the action button to board it"
    assert touchify("Fly to Haven Station and dock with [E]") == "Fly to Haven Station and dock with the action button"
    assert touchify("Waypoint set: Home  ([P] autopilot)") == "Waypoint set: Home  - Fly there from the galaxy map"
    assert touchify("Recovered a log. Read it in the Logbook [B].") == "Recovered a log. Read it in the Logbook (tap the objective)."
    assert "[" not in touchify("Long trip? TAB-select a target or click the galaxy map [M], then press [P].")
    assert touchify("No keys here.") == "No keys here."


def test_dialogue_uses_touch_words_on_phones(game):
    _touch_game(game)
    game.dialogue.queue.clear()
    game.dialogue.say([("ai", "Press [C] any time in space to hail them")])
    assert game.dialogue.queue[0][1] == "Hail them any time in space from the Pause menu"


def test_pc_never_shows_touch_controls(game):
    """Even an old settings file saying touch_controls: true leaves the PC version alone."""
    from stellar_forge.scenes.menus import SettingsScene
    game.settings.touch_controls = True
    game.apply_settings()
    assert not game.touch.enabled and not game.touch.active
    rows = [r[2] for r in SettingsScene(game).rows()]
    assert "touch" not in rows and "touch_controls" not in rows
    surf = pygame.Surface((1280, 720), pygame.SRCALPHA)
    game.touch.draw(surf)
    assert surf.get_bounding_rect().w == 0                  # nothing drawn


def test_tapping_your_rocket_opens_the_outpost(game):
    _touch_game(game)
    game.dialogue.queue.clear()
    game.scenes.top.pilot.x = 100
    game.screen = pygame.Surface((1280, 720))
    game.step(0.016)
    from stellar_forge.ui import hud
    r = hud.TAP_ZONES["rocket"]
    game.touch.handle_event(_finger(pygame.FINGERDOWN, r.centerx, r.centery, 4))
    for _ in range(3):
        game.step(0.016)
    assert type(game.scenes.top).__name__ in ("OutpostScene", "WarpScene")


def test_touch_settings_page(game, monkeypatch):
    from stellar_forge import config
    from stellar_forge.scenes.menus import SettingsScene, TouchSettingsScene
    _touch_game(game)
    monkeypatch.setattr(config, "IS_ANDROID", True)
    s = SettingsScene(game)
    assert "touch" in [r[2] for r in s.rows()]
    ts = TouchSettingsScene(game)
    game.scenes.push(ts)
    ts._cycle("touch_left_handed")
    assert game.settings.touch_left_handed is True
    ts._cycle("touch_size")
    assert game.settings.touch_size == 1.15
    ts.draw(pygame.Surface((1280, 720)))


def test_gamepad_hides_touch_controls():
    game = _make_game()
    assert game.touch.active
    game.input.pads[99] = object()
    assert not game.touch.active and game.touch.buttons() is not None
    game.input.pads.clear()


class TestAndroidConfig:
    def test_is_android_false_on_desktop(self):
        from stellar_forge.ui.touch import is_android
        assert is_android() is False

    def test_config_is_android_flag(self):
        from stellar_forge import config
        assert config.IS_ANDROID is False

    def test_android_helpers_are_safe_off_android(self):
        from stellar_forge.core import android
        assert 60 < android.screen_mm((2400, 1080)) < 80
        android.vibrate(20)
        android.multicast(True)
        android.multicast(False)

    def test_android_viewport_and_coordinate_mapping(self):
        game = _make_game()
        game._display = pygame.Surface((2400, 1080))
        vx, vy, vw, vh = game._viewport()
        assert (vw, vh) == (1920, 1080) and (vx, vy) == (240, 0)
        assert game.pos_to_canvas(240, 0) == (0, 0)
        assert game.pos_to_canvas(1200, 540) == (640, 360)
        cx, cy = game.norm_to_canvas(0.5, 0.5)
        assert abs(cx - 640) < 1 and abs(cy - 360) < 1
        game.space.on_enter()
        game.step(0.016, events=[])


def test_backgrounding_the_app_saves_and_pauses(game):
    from stellar_forge import config
    _touch_game(game)
    if config.SAVE_FILE.exists():
        config.SAVE_FILE.unlink()
    game.step(0.016, [pygame.event.Event(pygame.WINDOWFOCUSLOST)])
    game.step(0.016)
    assert type(game.scenes.top).__name__ == "PauseScene" and config.SAVE_FILE.exists()


def test_stronghold_room_buttons_stay_off_the_room(game):
    from stellar_forge import config
    from stellar_forge.scenes.stronghold import StrongholdScene
    _touch_game(game)
    room = StrongholdScene(game, game.scenes.top.planet, False)
    game.scenes.push(room)
    run(game, 0.1)
    t = game.touch
    assert t.profile() == "room"
    for _k, _l, r in t.top_pills():
        assert not r.colliderect(room.room_rect)
    for b in t.buttons():
        assert b.x - b.r > room.room_rect.right or b.x + b.r < room.room_rect.left
    assert {b.bid for b in t.buttons()} >= {"use", "leave"}
    assert config.SCREEN_W > 0


def test_map_has_its_own_close_button_on_phones():
    game = _make_game()
    from stellar_forge.scenes.map import MapScene
    m = MapScene(game, game.space)
    game.scenes.push(m)
    game.step(0.016)
    assert not game.touch._show_back_pill() and m._close_btn is not None
    c = m._close_btn.center
    m.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=c))
    m.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(c[0] + 8, c[1])))   # a wobbly tap
    game.step(0.016)
    assert game.scenes.top is not m


def test_outpost_and_warp_rows_are_tappable(game):
    from stellar_forge.scenes.outpost import OutpostScene, WarpScene
    _touch_game(game)
    o = OutpostScene(game, game.scenes.top.planet)
    game.scenes.push(o)
    run(game, 0.05)
    rows = o.rows()
    hit = o._row_rects(len(rows))[len(rows) - 1]
    o.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=hit.center, rel=(0, 0), buttons=(0, 0, 0)))
    assert o.index == len(rows) - 1
    w = WarpScene(game)
    assert w._row_rects() == [] or w._row_rects()[0].w > 0


def test_join_boxes_take_typed_text_and_taps():
    game = _make_game()
    from stellar_forge.scenes.menus import JoinScene
    j = JoinScene(game)
    game.scenes.push(j)
    name_box = j._field_rects()["name"]
    j.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=name_box.center))
    assert j.editing == "name"
    j.name = ""
    j.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="Nova"))
    j.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_w, mod=0, unicode="w", scancode=0))
    assert j.name == "Nova" and j.menu.index == 0          # typed letters never move the menu
    j._remember_name()
    assert game.settings.player_name == "Nova"


def test_logbook_swipe_scrolls():
    game = _make_game()
    from stellar_forge.scenes.logbook import LogbookScene
    lb = LogbookScene(game)
    lb.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(600, 300), rel=(0, -90), buttons=(1, 0, 0)))
    assert lb.scroll == 2


def test_cutscenes_advance_on_tap(game):
    from stellar_forge.scenes.act_two import CaptionScene
    _touch_game(game)
    game.dialogue.queue.clear()                   # (a running dialogue would take the Enter first)
    cs = CaptionScene(game, [("one", (255, 255, 255)), ("two", (255, 255, 255))], "TITLE")
    game.scenes.push(cs)
    run(game, 0.05)
    assert game.touch.profile() == "cinematic"
    t0 = cs.t
    game.touch.handle_event(_finger(pygame.FINGERDOWN, 600, 300, 3))
    game.step(0.016)
    assert cs.t >= 1.0 > t0                       # jumped to the first line


def test_station_on_a_phone_undock_and_buy_buttons(game):
    """No Q key on a phone: the station has an Undock button, and a tap selects (the card's button buys)."""
    from stellar_forge.scenes.station import StationScene
    _touch_game(game)
    game.launch(game.scenes.top.planet)
    run(game, 0.6)
    game.dialogue.queue.clear()
    body = next(b for sec in game.space.sectors for b in sec.stations)
    sc = StationScene(game, body)
    game.scenes.push(sc)
    game.screen = pygame.Surface((1280, 720))
    game.step(0.016)
    rects = sc._touch_rects
    assert rects["undock"] is not None and rects["act"] is not None
    credits = game.state.credits
    sc._set_tab(1)
    game.step(0.016)
    rows = sc.rows()
    r = dict(sc._row_rects(len(rows)))[1]
    sc.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))
    assert sc.index == 1 and game.state.credits == credits          # selecting never buys
    u = sc._touch_rects["undock"]
    sc.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=u.center))
    game.step(0.016)
    assert game.scenes.top is not sc


def test_no_keyboard_keys_drawn_on_phones(game):
    from stellar_forge.ui import hud
    from stellar_forge.ui.touchtext import on_screen
    hud.TOUCH_UI = True
    try:
        assert on_screen("Restores pilot HP on foot when you press [H].") == \
            "Restores pilot HP on foot when you tap your vitals."
        assert on_screen("Left/Right choose  ·  Enter select  ·  Esc back") == "tap a world"
        assert on_screen("Plain words") == "Plain words"
    finally:
        hud.TOUCH_UI = False
    assert on_screen("press [H]") == "press [H]"                       # PC: untouched


def test_canvas_refits_when_the_phone_window_grows(game, monkeypatch):
    """Android hides the status bar after start-up: the picture must re-fit, never keep black bars."""
    from stellar_forge import config
    from stellar_forge.ui import hud
    monkeypatch.setattr(config, "SCREEN_W", config.SCREEN_W)            # restored after the test
    game._display = pygame.Surface((2400, 1010))                       # before the status bar hid
    monkeypatch.setattr(pygame.display, "get_window_size", lambda: (2400, 1080))
    monkeypatch.setattr(pygame.display, "get_surface", lambda: pygame.Surface((2400, 1080)))
    game._sync_display()
    assert game._display.get_size() == (2400, 1080)
    assert config.SCREEN_W == 1600 and game.screen.get_size() == (1600, 720)
    assert game._viewport() == (0, 0, 2400, 1080)                       # fills the whole screen
    game.step(0.016)
    monkeypatch.undo()
    hud.refresh_layout()
