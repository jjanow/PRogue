"""The review tool's overworld window (checkout-only; needs pygame-ce)."""
from __future__ import annotations

import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(find_spec("pygame") is not None, "pygame-ce is optional")
class WorldFrameTests(unittest.TestCase):
    def test_world_frame_draws_the_requested_place(self) -> None:
        import pygame
        with patch.dict("os.environ", {"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}):
            from classes.game_config import OverworldConfig
            from tools.tiles.review import WINDOW, main, world_frame

            self.addCleanup(pygame.quit)
            config = OverworldConfig(width=80, height=60)
            near = world_frame(3, config, 24, (0, 0))
            self.assertEqual(near.get_size(), WINDOW)
            data = pygame.image.tobytes(near, "RGB")
            self.assertEqual(pygame.image.tobytes(world_frame(3, config, 24, (0, 0)), "RGB"), data)
            self.assertNotEqual(pygame.image.tobytes(world_frame(3, config, 24, (79, 59)), "RGB"), data)

            with patch("tools.tiles.review.world_frame", return_value=near) as frame, patch(
                    "pygame.image.save") as save, patch("builtins.print"):
                main(["out.png", "--world", "256x128", "--at", "9,8", "--climate=-1,2,0,1", "--sight", "--seed", "5"])
            seed, world, size, position, tileset, sight = frame.call_args.args
            self.assertEqual((seed, world.width, world.height, size, position, tileset, sight),
                             (5, 256, 128, 40, (9, 8), None, True))
            self.assertEqual((world.sea_level, world.temperature, world.rainfall, world.ruggedness), (-1, 2, 0, 1))
            save.assert_called_once_with(near, Path("out.png"))
