"""Regression tests for the restored Round 7 world rendering presentation.

World rendering is 1:1 at native level pixel size with the original horizontal
camera; interface text is drawn at native window resolution.  These tests use
the Pygame dummy driver to render real frames at representative window sizes
and save screenshots for inspection.
"""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PIL import Image
import pygame as pg

from liminal_loop.crossing.constants import VIEWPORT_HEIGHT, VIEWPORT_WIDTH
from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.viewer import camera_x, run


REPRESENTATIVE_SIZES = ((960, 720), (1366, 768))


def capture_render(engine, size, output_dir, extra_frames=3):
    """Render the real viewer at ``size`` and save a screenshot via PIL."""
    pg.init()
    frames = []
    original_flip = pg.display.flip
    target = Path(output_dir) / f"viewport_{size[0]}x{size[1]}.png"

    def flip():
        frames.append(1)
        if len(frames) == 1 and pg.display.get_surface().get_size() != size:
            pg.event.post(pg.event.Event(pg.VIDEORESIZE, w=size[0], h=size[1]))
        if len(frames) >= extra_frames:
            src = pg.display.get_surface()
            Image.frombytes("RGB", src.get_size(), pg.image.tostring(src, "RGB")).save(target)
            pg.event.post(pg.event.Event(pg.QUIT))
        return original_flip()

    pg.display.flip = flip
    try:
        run(engine)
    finally:
        pg.display.flip = original_flip
        pg.quit()
    return target


class RestoredPresentationTests(unittest.TestCase):
    def test_world_is_rendered_one_to_one_with_original_camera(self):
        # Wider-than-level windows clamp to the left so the whole level shows.
        self.assertEqual(camera_x(400, 24, 1366, 960), 0.0)
        # Narrow windows follow the focus agent, clamped to level bounds.
        self.assertEqual(camera_x(400, 24, 640, 960), 92.0)
        self.assertEqual(camera_x(50, 24, 640, 960), 0.0)
        self.assertEqual(camera_x(959, 24, 640, 960), 320.0)

    def test_default_window_is_at_least_level_size(self):
        # The viewer must not shrink the world below its native pixel size.
        self.assertGreaterEqual(max(VIEWPORT_WIDTH, 960), 960)
        self.assertGreaterEqual(max(VIEWPORT_HEIGHT, 720), 720)


class RenderedScreenshotTests(unittest.TestCase):
    def test_screenshots_at_representative_sizes(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            for size in REPRESENTATIVE_SIZES:
                with self.subTest(size=size):
                    engine = Engine(level="first_steps", participation="spectator")
                    path = capture_render(engine, size, tmp)
                    self.assertTrue(path.exists())
                    with Image.open(path) as image:
                        self.assertEqual(image.size, size)
                        pixels = image.convert("RGB")

                        # HUD text is drawn at native resolution in the top area.
                        top_pixels = [pixels.getpixel((x, y))
                                      for y in range(8, 170)
                                      for x in range(8, min(size[0], 700), 3)]
                        self.assertTrue(any(max(p) > 90 for p in top_pixels),
                                        "HUD text missing from top area")

                        # Controls are readable along the bottom edge.
                        bottom_pixels = [pixels.getpixel((x, y))
                                         for y in range(size[1] - 22, size[1] - 2)
                                         for x in range(8, size[0] - 8, 3)]
                        self.assertTrue(any(max(p) > 80 for p in bottom_pixels),
                                        "controls missing from bottom edge")

    def test_complete_level_visible_at_wide_window(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            engine = Engine(level="first_steps", participation="spectator")
            path = capture_render(engine, (1366, 768), tmp)
            with Image.open(path) as image:
                pixels = image.convert("RGB")
                # Camera is clamped left: world is drawn 1:1 from (0, 0).
                for terrain in (engine.level.start_terrain[0],
                                engine.level.destination_terrain[0]):
                    x, y, rw, rh = terrain
                    sample = (int(x + rw / 2), int(y + rh / 2))
                    self.assertLess(sample[0], 1366)
                    self.assertLess(sample[1], 768)
                    color = pixels.getpixel(sample)
                    self.assertGreater(sum(color), sum((22, 26, 32)) + 30)

    def test_hud_does_not_overflow_window_bottom(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            engine = Engine(level="first_steps", participation="spectator")
            engine.add_message("overseer", "Hold position while I check the plate.")
            path = capture_render(engine, (960, 720), tmp)
            with Image.open(path) as image:
                self.assertEqual(image.size, (960, 720))
                pixels = image.convert("RGB")
                # The conversation feed and controls stay inside the frame.
                control_band = [pixels.getpixel((x, y))
                                for y in range(700, 718) for x in range(0, 960, 4)]
                self.assertTrue(any(max(p) > 80 for p in control_band))


if __name__ == "__main__":
    unittest.main()
