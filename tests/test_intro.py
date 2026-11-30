"""The opening cinematic: plays every chapter, skips cleanly, hands over to the game."""
import pygame

from conftest import key, run


def _intro(game, done):
    from stellar_forge.scenes.intro import IntroScene
    sc = IntroScene(game, on_done=lambda: done.append(True))
    game.scenes.switch(sc, fade=False)
    return sc


def test_intro_plays_every_chapter_to_the_mission_card(game):
    from stellar_forge.scenes.intro import SHOT_IDS
    done = []
    sc = _intro(game, done)
    seen = []
    for _ in range(int(125 / 0.1)):              # coarse steps still draw every frame of every chapter
        game.step(0.1, [])
        if not seen or seen[-1] != sc.shot:
            seen.append(sc.shot)
        if sc.shot == "card":
            break
    assert seen == SHOT_IDS
    run(game, 1.0)
    assert not done                              # the mission card waits for the player
    run(game, 0.05, [key(pygame.K_RETURN)])
    assert done == [True]


def test_intro_chapter_skip_and_hold_to_skip(game):
    done = []
    sc = _intro(game, done)
    run(game, 0.1, [key(pygame.K_RETURN)])
    assert sc.shot == "smiths"
    run(game, 0.1, [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(600, 300))])
    run(game, 1.0)                               # a long press jumps to the mission card
    assert sc.shot == "card"
    run(game, 0.05, [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(600, 300))])
    assert not done
    run(game, 0.6)
    run(game, 0.05, [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(600, 300))])
    run(game, 0.05, [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(600, 300))])
    assert done == [True]


def test_intro_holds_back_story_dialogue_until_it_ends(game):
    game.dialogue.say([("ai", "Cryo-sleep terminated.")])
    done = []
    _intro(game, done)
    assert not game.dialogue.active
    run(game, 0.1, [key(pygame.K_ESCAPE)])
    run(game, 0.6)
    run(game, 0.05, [key(pygame.K_RETURN)])
    assert done and game.dialogue.active


def test_intro_is_not_on_the_title_menu(game):
    """It plays when a world is created, not from the title screen."""
    from stellar_forge.scenes.menus import TitleScene
    t = TitleScene(game)
    assert "Watch Intro" not in [i[0] for i in t.menu.items]
