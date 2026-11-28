"""Tests for the touch control overlay and Android config."""
import os

import pygame

# ---------------------------------------------------------------------------
# Touch overlay unit tests
# ---------------------------------------------------------------------------

def _make_game():
    """Lightweight Game-like stub for touch tests."""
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
    return game


class TestTouchOverlay:
    def test_overlay_exists_on_game(self):
        game = _make_game()
        from stellar_forge.ui.touch import TouchOverlay
        assert isinstance(game.touch, TouchOverlay)

    def test_overlay_disabled_by_default_on_desktop(self):
        game = _make_game()
        # On a normal desktop, touch should be disabled unless setting is on
        assert game.touch.enabled is False or os.environ.get("ANDROID_ARGUMENT")

    def test_enable_via_settings(self):
        game = _make_game()
        game.settings.touch_controls = True
        game.apply_settings()
        assert game.touch.enabled is True

    def test_finger_down_produces_virtual_key(self):
        game = _make_game()
        game.touch.enabled = True
        # Simulate a FINGERDOWN in the primary FIRE button zone
        from stellar_forge import config
        key, _lbl, bx, by, _r, _hi = game.touch._action_buttons()[0]
        nx = bx / config.SCREEN_W
        ny = by / config.SCREEN_H
        event = pygame.event.Event(pygame.FINGERDOWN, x=nx, y=ny,
                                   finger_id=1, dx=0.0, dy=0.0, pressure=1.0)
        consumed = game.touch.handle_event(event)
        assert consumed is True
        assert key in game.touch.held

    def test_finger_up_releases_key(self):
        game = _make_game()
        game.touch.enabled = True
        from stellar_forge import config
        key, _lbl, bx, by, _r, _hi = game.touch._action_buttons()[0]
        nx = bx / config.SCREEN_W
        ny = by / config.SCREEN_H
        down = pygame.event.Event(pygame.FINGERDOWN, x=nx, y=ny,
                                  finger_id=2, dx=0.0, dy=0.0, pressure=1.0)
        game.touch.handle_event(down)
        assert key in game.touch.held
        up = pygame.event.Event(pygame.FINGERUP, x=nx, y=ny,
                                finger_id=2, dx=0.0, dy=0.0, pressure=0.0)
        game.touch.handle_event(up)
        assert key not in game.touch.held

    def test_smart_context_button_and_map_back_pill(self):
        game = _make_game()
        game.touch.enabled = True
        # Space: default smart action is AUTO; when dock_target is set it becomes DOCK (E)
        key, lbl, hi = game.touch._smart_action()
        assert lbl == "AUTO" and not hi
        game.space.dock_target = object()
        key, lbl, hi = game.touch._smart_action()
        assert key == pygame.K_e and lbl == "DOCK" and hi
        game.space.dock_target = None
        game.space.land_target = object()
        key, lbl, hi = game.touch._smart_action()
        assert key == pygame.K_l and lbl == "LAND" and hi

        # MapScene shows Back pill and tapping it posts ESC
        from stellar_forge.scenes.map import MapScene
        from stellar_forge import config
        m = MapScene(game, game.space)
        game.scenes.push(m)
        assert game.touch._show_back_pill() is True
        br = game.touch._back_rect()
        ev = pygame.event.Event(pygame.FINGERDOWN, x=br.centerx / config.SCREEN_W,
                                y=br.centery / config.SCREEN_H, finger_id=9, dx=0.0, dy=0.0, pressure=1.0)
        assert game.touch.handle_event(ev) is True

    def test_joystick_produces_directional_keys(self):
        game = _make_game()
        game.touch.enabled = True
        from stellar_forge import config
        from stellar_forge.ui.touch import _JOY_CX, _JOY_CY
        # Finger down in the joystick zone, then move right
        cx_norm = _JOY_CX / config.SCREEN_W
        cy_norm = _JOY_CY / config.SCREEN_H
        down = pygame.event.Event(pygame.FINGERDOWN, x=cx_norm, y=cy_norm,
                                  finger_id=3, dx=0.0, dy=0.0, pressure=1.0)
        game.touch.handle_event(down)
        # Move right
        right_x = (_JOY_CX + 70) / config.SCREEN_W
        move = pygame.event.Event(pygame.FINGERMOTION, x=right_x, y=cy_norm,
                                  finger_id=3, dx=0.01, dy=0.0, pressure=1.0)
        game.touch.handle_event(move)
        assert pygame.K_d in game.touch.held

    def test_draw_does_not_crash(self):
        game = _make_game()
        game.touch.enabled = True
        surf = pygame.Surface((1280, 720), pygame.SRCALPHA)
        # Should not raise in either mode
        game.touch.draw(surf)
        # Switch to on-foot scene stub
        game.scenes.top.on_foot = True
        game.touch.draw(surf)

    def test_touch_held_merged_into_input_pressed(self):
        game = _make_game()
        game.touch.enabled = True
        game.touch.held.add(pygame.K_w)
        pressed = game.input.pressed()
        assert pressed[pygame.K_w]

    def test_non_touch_event_not_consumed(self):
        game = _make_game()
        game.touch.enabled = True
        event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0,
                                   unicode=" ", scancode=0)
        consumed = game.touch.handle_event(event)
        assert consumed is False


class TestAndroidConfig:
    def test_is_android_false_on_desktop(self):
        from stellar_forge.ui.touch import is_android
        assert is_android() is False

    def test_config_is_android_flag(self):
        from stellar_forge import config
        assert config.IS_ANDROID is False

    def test_touch_controls_in_settings(self):
        from stellar_forge.core.settings import Settings
        s = Settings()
        assert hasattr(s, "touch_controls")
        assert s.touch_controls is False

    def test_android_viewport_and_coordinate_mapping(self):
        game = _make_game()
        # Simulate a 20:9 phone display (2400x1080) with 1280x720 canvas
        game._display = pygame.Surface((2400, 1080))
        vx, vy, vw, vh = game._viewport()
        assert (vw, vh) == (1920, 1080) and (vx, vy) == (240, 0)
        assert game.pos_to_canvas(240, 0) == (0, 0)
        assert game.pos_to_canvas(1200, 540) == (640, 360)
        cx, cy = game.norm_to_canvas(0.5, 0.5)
        assert abs(cx - 640) < 1 and abs(cy - 360) < 1
        game.space.on_enter()
        game.step(0.016, events=[])

