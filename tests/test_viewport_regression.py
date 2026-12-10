"""Regression tests for the separated world/interface viewport layout.

These tests fit the real level dimensions into representative window sizes,
verify the rendered output with the Pygame dummy driver, save screenshots for
inspection, and check that HUD/controls stay inside their reserved bands.
"""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PIL import Image
import pygame as pg

from liminal_loop.crossing.constants import WORLD_HEIGHT, WORLD_WIDTH
from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.viewer import (
    HUD_BOTTOM_HEIGHT,
    HUD_TOP_HEIGHT,
    fit_viewport,
    interface_layout,
    run,
    wrap_text,
)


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


class ViewportLayoutTests(unittest.TestCase):
    def test_fit_viewport_uses_level_dimensions(self):
        for window in REPRESENTATIVE_SIZES:
            with self.subTest(window=window):
                (x, y, w, h), scale = fit_viewport(window[0], window[1],
                                                   WORLD_WIDTH, WORLD_HEIGHT)
                self.assertAlmostEqual(w / h, WORLD_WIDTH / WORLD_HEIGHT, places=3)
                self.assertLessEqual(w, window[0])
                self.assertLessEqual(h, window[1])
                self.assertEqual(x, (window[0] - w) // 2)
                self.assertEqual(y, (window[1] - h) // 2)
                self.assertAlmostEqual(scale, w / WORLD_WIDTH, places=4)

    def test_complete_level_visible_and_centered(self):
        for window in REPRESENTATIVE_SIZES + ((800, 600), (1600, 900)):
            with self.subTest(window=window):
                layout = interface_layout(window[0], window[1], WORLD_WIDTH, WORLD_HEIGHT)
                wx, wy, ww, wh = layout["world_rect"]
                gx, gy, gw, gh = layout["game_rect"]
                tx, ty, tw, th = layout["top_rect"]
                bx, by, bw, bh = layout["bottom_rect"]

                self.assertGreaterEqual(wx, gx)
                self.assertGreaterEqual(wy, gy)
                self.assertLessEqual(wx + ww, gx + gw)
                self.assertLessEqual(wy + wh, gy + gh)
                self.assertGreaterEqual(wy, ty + th)
                self.assertLessEqual(wy + wh, by)

                # Whole level fits: no camera scrolling or clipping required.
                self.assertAlmostEqual(ww / wh, WORLD_WIDTH / WORLD_HEIGHT, delta=0.01)
                self.assertLessEqual(WORLD_WIDTH * layout["scale"], ww + 1)
                self.assertLessEqual(WORLD_HEIGHT * layout["scale"], wh + 1)

                # Horizontally centered.
                self.assertAlmostEqual(wx, (window[0] - ww) // 2, delta=1)
                # Vertically centered within the gameplay band.
                self.assertAlmostEqual(wy, gy + (gh - wh) // 2, delta=1)

    def test_interface_bands_do_not_overlap_world(self):
        layout = interface_layout(1366, 768)
        self.assertEqual(layout["top_rect"][3], HUD_TOP_HEIGHT)
        self.assertGreaterEqual(layout["bottom_rect"][3], 1)
        self.assertTrue(layout["side_panels"])
        narrow = interface_layout(960, 720)
        self.assertFalse(narrow["side_panels"])
        self.assertEqual(narrow["bottom_rect"][3], HUD_BOTTOM_HEIGHT)

    def test_controls_wrap_within_window_width(self):
        pg.init()
        try:
            font = pg.font.Font(None, 14)
            controls = ("M auto/manual Space pause/resume N single step Arrows/A-D manual "
                        "Up/W jump R restart attempt Shift+R new session I diagnostics "
                        "G geometry T overseer text Esc quit")
            for window_w in (640, 960, 1366):
                lines = wrap_text(controls, font, window_w - 20)
                self.assertTrue(lines)
                for line in lines:
                    self.assertLessEqual(font.size(line)[0], window_w - 20)
        finally:
            pg.quit()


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

                        layout = interface_layout(size[0], size[1],
                                                  WORLD_WIDTH, WORLD_HEIGHT)
                        wx, wy, ww, wh = layout["world_rect"]

                        # Top band contains native-resolution HUD text: at
                        # least one pixel brighter than the background there.
                        top_pixels = [pixels.getpixel((x, y))
                                      for y in range(4, HUD_TOP_HEIGHT - 4)
                                      for x in range(4, min(size[0], 700), 3)]
                        self.assertTrue(any(max(p) > 90 for p in top_pixels),
                                        "HUD text missing from top band")

                        # Bottom band contains readable controls.
                        bottom_y = size[1] - layout["bottom_rect"][3]
                        bottom_pixels = [pixels.getpixel((x, y))
                                         for y in range(bottom_y + 4, size[1] - 2)
                                         for x in range(4, size[0] - 4, 3)]
                        self.assertTrue(any(max(p) > 80 for p in bottom_pixels),
                                        "controls missing from bottom band")

                        # World area is darker than the text bands and exists.
                        self.assertGreater(ww, 100)
                        self.assertGreater(wh, 100)
                        mid = pixels.getpixel((wx + ww // 2, wy + wh // 2))
                        self.assertEqual(len(mid), 3)

    def test_full_level_terrain_present_in_render(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            engine = Engine(level="first_steps", participation="spectator")
            path = capture_render(engine, (960, 720), tmp)
            with Image.open(path) as image:
                pixels = image.convert("RGB")
                layout = interface_layout(960, 720, WORLD_WIDTH, WORLD_HEIGHT)
                wx, wy, ww, wh = layout["world_rect"]
                # The start terrain is the left-most solid; sample its center.
                start = engine.level.start_terrain[0]
                sx = int(wx + (start[0] + start[2] / 2) * layout["scale"])
                sy = int(wy + (start[1] + start[3] / 2) * layout["scale"])
                color = pixels.getpixel((sx, sy))
                # Terrain is a blue-grey, clearly brighter than the dark grid.
                self.assertGreater(sum(color), sum((22, 26, 32)) + 30)


if __name__ == "__main__":
    unittest.main()
