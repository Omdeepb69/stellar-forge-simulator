"""Every ship in space scales with the camera, so proportions hold at Close, Medium and Far."""
import pygame
from pygame.math import Vector2


def _drawn_height(entity, cam, *args):
    surf = pygame.Surface((1280, 720), pygame.SRCALPHA)
    entity.draw(surf, cam, *args)
    return surf.get_bounding_rect().height


def test_enemies_shrink_with_the_camera_like_the_player(game):
    from stellar_forge.entities.enemies import Raider
    sp = game.space
    ship = sp.ship
    raider = Raider(game, Vector2(ship.pos), 1.0)
    raider.angle = ship.angle = 0
    heights = {}
    for z in (1.0, 0.55, 0.24):
        sp.camera.zoom, sp.camera.pos = z, Vector2(ship.pos)
        heights[z] = (_drawn_height(raider, sp.camera), _drawn_height(ship, sp.camera, 0.0))
    for k in (0, 1):                                  # raider, then player: both shrink at every step
        assert heights[1.0][k] > heights[0.55][k] > heights[0.24][k]
    ratios = [r / p for r, p in heights.values()]
    assert max(ratios) - min(ratios) < 0.35           # the raider:player ratio barely moves
