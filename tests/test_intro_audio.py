"""The intro's scored soundtrack: every cue renders cleanly and plays in sync with the picture."""
import time

import numpy as np
import pytest


def test_every_cue_renders_clean_stems():
    from stellar_forge.core import intro_audio as ia
    for name, length in ia.CUE_LEN.items():
        stems = ia.render(name)
        assert set(stems) == {"music", "fx"}
        for x in stems.values():
            assert x.shape == (int(length * ia.RATE), 2)
            assert np.isfinite(x).all() and np.abs(x).max() <= 1.0
            assert np.abs(x).max() > 0.05                      # not silent


def test_big_hits_land_on_their_frames():
    """The impacts are scored to picture: Earth-Prime breaks at 9.0s, the title slams at 0.35s."""
    from stellar_forge.core import intro_audio as ia
    for name, at in (("fall", 9.0), ("title", 0.35), ("voyager", 11.0)):
        fx = np.abs(ia.render(name)["fx"]).mean(axis=1)
        i = int(at * ia.RATE)
        before = fx[i - int(0.3 * ia.RATE):i - 200].max()
        after = fx[i:i + int(0.15 * ia.RATE)].max()
        assert after > 2 * before, name


def test_score_renders_the_skipped_to_chapter_first(game):
    from stellar_forge.core import intro_audio as ia
    from stellar_forge.scenes.intro import SHOT_IDS
    if not game.audio.enabled:
        pytest.skip("no mixer")
    ia._PCM.clear()
    score = ia.IntroScore(game, SHOT_IDS)
    try:
        score.play("fall")                       # the player skipped straight to chapter III
        deadline = time.time() + 30
        while "fall" not in score.ready and time.time() < deadline:
            time.sleep(0.05)
        assert "fall" in score.ready
        score.update(2.0)                        # late: it starts 2s in, in sync
        assert score.playing == "fall"
        score.play("card", keep_tail=True)       # the mission card lets the title ring out
        assert score.want is None
    finally:
        score.close()
    import pygame
    assert pygame.mixer.set_reserved(2) >= 0
