"""Named worlds, world settings, and hosting a world picked from the three slots."""
import pygame
import pytest

from conftest import key, run


def test_world_settings_apply_to_gameplay(game):
    from stellar_forge.systems import world_settings as ws
    st = game.state
    assert st.world == ws.defaults() and st.credits == 150
    st.credits = 0
    st.world["rewards"] = "high"
    st.earn(100)
    assert st.credits == 150
    st.world["enemies"] = "low"
    kept = sum(ws.keep_creature(st.world, f"c{i}") for i in range(400))
    assert 140 < kept < 260                                # about half the creatures
    st.world["enemies"] = "high"
    assert all(ws.keep_creature(st.world, f"c{i}") for i in range(50))
    assert any(ws.extra_creature(st.world, f"c{i}") for i in range(50))
    ws.cycle(st.world, "max_players", 1)
    assert ws.choice(st.world, "max_players") == "2"       # 4 wraps to 2


def test_new_game_uses_name_and_starting_credits(game):
    game.new_game(seed=5, name="  Deep   Blue  ", world={"start_credits": "high"}, switch_scene=False)
    st = game.state
    assert st.world_name == "Deep Blue" and st.credits == 1000
    game.save()
    from stellar_forge.core.game_state import GameState
    again = GameState.load()
    assert again.world_name == "Deep Blue" and again.world["start_credits"] == "high"


def test_world_settings_scene_locks_starting_credits_later(game):
    from stellar_forge.scenes.menus import WorldSettingsScene
    created = WorldSettingsScene(game, game.state.world, creating=True)
    later = WorldSettingsScene(game, game.state.world, creating=False)
    assert "start_credits" in created._rows() and "start_credits" not in later._rows()
    game.scenes.push(later)
    run(game, 0.05, [key(pygame.K_RIGHT)])                # Enemy density: normal -> high
    assert game.state.world["enemies"] == "high"
    run(game, 0.05, [key(pygame.K_ESCAPE)])
    assert game.scenes.top is not later
    surf = pygame.Surface((1280, 720))
    created.draw(surf)


def test_pause_menu_offers_world_settings(game):
    from stellar_forge.scenes.menus import PauseScene
    labels = [i[0] for i in PauseScene(game).menu.items]
    assert "World settings" in labels


def test_host_must_pick_a_world_slot(game, tmp_path):
    from stellar_forge import config
    from stellar_forge.core.game_state import slot_path
    from stellar_forge.scenes.menus import HostScene, NewGameScene, SlotScene, TitleScene
    game.select_save(slot_path(0))
    game.new_game(seed=31, name="Alpha", switch_scene=False)       # slot 1 holds "Alpha"
    game.scenes.switch(TitleScene(game), fade=False)
    run(game, 2.0)
    t = game.scenes.top
    labels = [i[0] for i in t.menu.items]
    t.menu.index = labels.index("Host Co-op")
    run(game, 0.1, [key(pygame.K_RETURN)])
    slots = game.scenes.top
    assert isinstance(slots, SlotScene) and slots.mode == "host"
    slots.draw(pygame.Surface((1280, 720)))

    # an existing world: it is loaded and the Host screen names it
    slots._pick(0)
    run(game, 0.05)
    hs = game.scenes.top
    assert isinstance(hs, HostScene) and game.state.world_name == "Alpha"
    hs.draw(pygame.Surface((1280, 720)))
    run(game, 0.05, [key(pygame.K_ESCAPE)])
    assert game.scenes.top is slots

    # an empty slot: create (and name) a world first, then land on the Host screen
    slots._pick(2)
    ng = game.scenes.top
    assert isinstance(ng, NewGameScene) and ng.on_created is not None
    ng.name = "Beta"
    ng._launch()
    run(game, 0.5)
    from stellar_forge.scenes.intro import IntroScene
    assert isinstance(game.scenes.top, IntroScene)            # a new world opens with the cinematic
    run(game, 0.1, [key(pygame.K_ESCAPE)])
    run(game, 0.6)
    run(game, 0.05, [key(pygame.K_RETURN)])
    run(game, 0.8)
    assert isinstance(game.scenes.top, HostScene)             # ...then the Host screen
    assert game.state.world_name == "Beta" and config.SAVE_FILE == slot_path(2)
    assert slot_path(0).exists()                                     # Alpha untouched


def test_hosting_respects_max_players(game):
    from stellar_forge.net.session import NetClient
    game.state.world["max_players"] = "2"
    port = game.host_multiplayer(port=0, name="Cap")
    try:
        c1 = NetClient("127.0.0.1", port, name="One")
        c1.connect()
        with pytest.raises(ConnectionError):
            NetClient("127.0.0.1", port, name="Two").connect()
        c1.stop()
    finally:
        game.stop_multiplayer()


def test_guest_never_overwrites_their_save_slot(game, tmp_path):
    """Joining a friend's world keeps the guest's own slot file untouched."""
    from stellar_forge import config
    from stellar_forge.core.game import Game
    from stellar_forge.core.game_state import slot_path

    game.state.world_name = "Host Land"
    port = game.host_multiplayer(port=0, name="Host")
    guest = Game(headless=True)
    try:
        guest.select_save(slot_path(1))
        guest.new_game(seed=1234, name="Mine", switch_scene=False)
        before = slot_path(1).read_text()
        guest.join_multiplayer("127.0.0.1", port=port, name="Guest")
        assert guest.state.seed == game.state.seed and guest.state.world_name == "Host Land"
        guest.state.credits = 99_999
        guest.save()
        assert slot_path(1).read_text() == before
        assert config.SAVE_FILE.name == f"coop_{game.state.seed}.json"
    finally:
        guest.stop_multiplayer()
        game.stop_multiplayer()


def test_handshake_skips_frames_that_race_the_welcome():
    import socket
    import threading
    from stellar_forge.net.protocol import recv_handshake, send_msg
    a, b = socket.socketpair()

    def host():
        send_msg(b, {"t": "world", "players": []})
        send_msg(b, {"t": "welcome", "pid": 3})
    threading.Thread(target=host).start()
    msg = recv_handshake(a)
    assert msg["t"] == "welcome" and msg["pid"] == 3
    a.close()
    b.close()


def test_continue_lets_you_pick_which_world(game):
    import os
    import time
    from stellar_forge.core.game_state import slot_path
    from stellar_forge.scenes.menus import SlotScene, TitleScene
    game.select_save(slot_path(0))
    game.new_game(seed=11, name="Older", switch_scene=False)
    game.select_save(slot_path(2))
    game.new_game(seed=22, name="Newest", switch_scene=False)
    t = time.time()
    os.utime(slot_path(0), (t - 100, t - 100))              # slot 3 was played last
    game.scenes.switch(TitleScene(game), fade=False)
    run(game, 2.0)
    title = game.scenes.top
    labels = [i[0] for i in title.menu.items]
    assert labels[0] == "Continue" and "Load Game" not in labels
    title.menu.index = 0
    run(game, 0.05, [key(pygame.K_RETURN)])
    slots = game.scenes.top
    assert isinstance(slots, SlotScene) and slots.mode == "load" and slots.index == 2
    slots._pick(0)                                           # ...but continue the older world
    run(game, 1.0)
    assert game.state.world_name == "Older"
