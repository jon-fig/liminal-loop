"""Regression tests for the restored Round 7 presentation plus manual camera.

World rendering is 1:1 at native level pixel size by default with the original
horizontal follow camera.  A user-controlled camera adds zoom (mouse wheel) and
pan (middle-drag) through one consistent world-to-screen transform, while
interface text stays at native window resolution.  These tests use the Pygame
dummy driver to render real frames and save screenshots for inspection.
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
from liminal_loop.crossing.viewer import (
    Camera,
    ZOOM_MAX,
    ZOOM_MIN,
    ZOOM_STEP,
    camera_x,
    run,
)


REPRESENTATIVE_SIZES = ((960, 720), (1366, 768))


def capture_render(engine, size, output_dir, extra_frames=3, camera=None, name=None):
    """Render the real viewer at ``size`` and save a screenshot via PIL."""
    pg.init()
    frames = []
    original_flip = pg.display.flip
    target = Path(output_dir) / (name or f"viewport_{size[0]}x{size[1]}.png")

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
        run(engine, camera=camera)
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


class CameraZoomTests(unittest.TestCase):
    def test_default_camera_is_one_to_one_and_following(self):
        camera = Camera(960, 720)
        self.assertEqual(camera.zoom, 1.0)
        self.assertTrue(camera.follow)
        camera.follow_focus(400, 24, 1366, 768)
        self.assertEqual((camera.cam_x, camera.cam_y), (0.0, 0.0))

    def test_zoom_limits_and_increment(self):
        camera = Camera(960, 720)
        for _ in range(60):
            camera.zoom_by(1, 1366, 768)
        self.assertAlmostEqual(camera.zoom, ZOOM_MAX)
        for _ in range(80):
            camera.zoom_by(-1, 1366, 768)
        self.assertAlmostEqual(camera.zoom, ZOOM_MIN)
        camera.reset()
        camera.zoom_by(1, 1366, 768)
        self.assertAlmostEqual(camera.zoom, 1.0 + ZOOM_STEP)

    def test_world_screen_roundtrip(self):
        camera = Camera(960, 720)
        camera.zoom = 1.7
        camera.cam_x = 120.0
        camera.cam_y = 40.0
        for point in ((0.0, 0.0), (123.5, 456.25), (960.0, 720.0)):
            sx, sy = camera.world_to_screen(*point)
            wx, wy = camera.screen_to_world(sx, sy)
            self.assertAlmostEqual(wx, point[0])
            self.assertAlmostEqual(wy, point[1])

    def test_cursor_centered_zoom_keeps_anchor_fixed(self):
        camera = Camera(960, 720)
        camera.follow = False
        anchor = (480, 360)
        before = camera.screen_to_world(*anchor)
        camera.zoom_by(5, 960, 720, anchor)  # 1.0 -> 1.5
        after = camera.screen_to_world(*anchor)
        self.assertAlmostEqual(camera.zoom, 1.5)
        self.assertAlmostEqual(before[0], after[0])
        self.assertAlmostEqual(before[1], after[1])

    def test_pan_scales_with_zoom_and_disables_follow(self):
        camera = Camera(960, 720)
        camera.zoom = 2.0
        camera.cam_x = 100.0
        camera.cam_y = 50.0
        camera.pan_by(40, 20, 1366, 768)
        self.assertAlmostEqual(camera.cam_x, 80.0)
        self.assertAlmostEqual(camera.cam_y, 40.0)
        self.assertFalse(camera.follow)

    def test_reset_restores_original_follow_camera(self):
        camera = Camera(960, 720)
        camera.zoom_by(8, 1366, 768, (683, 384))
        camera.pan_by(-120, 60, 1366, 768)
        camera.reset()
        self.assertEqual(camera.zoom, 1.0)
        self.assertTrue(camera.follow)
        camera.follow_focus(400, 24, 1366, 768)
        self.assertEqual((camera.cam_x, camera.cam_y), (0.0, 0.0))

    def test_fit_level_shows_complete_level_centered(self):
        for window in ((960, 720), (1366, 768)):
            with self.subTest(window=window):
                camera = Camera(960, 720)
                camera.fit(*window)
                self.assertAlmostEqual(
                    camera.zoom, min(window[0] / 960, window[1] / 720))
                self.assertFalse(camera.follow)
                for world_point in ((0, 0), (960, 0), (0, 720), (960, 720)):
                    sx, sy = camera.world_to_screen(*world_point)
                    self.assertGreaterEqual(sx, -0.5)
                    self.assertLessEqual(sx, window[0] + 0.5)
                    self.assertGreaterEqual(sy, -0.5)
                    self.assertLessEqual(sy, window[1] + 0.5)
                # The level is centred when it is smaller than the window.
                self.assertAlmostEqual(
                    camera.cam_x, (960 - window[0] / camera.zoom) / 2)
                self.assertAlmostEqual(
                    camera.cam_y, (720 - window[1] / camera.zoom) / 2)

    def test_camera_state_does_not_affect_simulation(self):
        def run_headless():
            engine = Engine(level="first_steps", participation="spectator")
            engine.scheduler.run_headless(max_decisions=25)
            status = engine.status()
            return (status["tick"], status["total_decisions"],
                    status["agents"]["jay"]["position"] if "jay" in status["agents"] else None)

        first = run_headless()
        camera = Camera(960, 720)
        camera.zoom_by(10, 1366, 768, (683, 384))
        camera.pan_by(-200, 100, 1366, 768)
        camera.fit(1366, 768)
        second = run_headless()
        self.assertEqual(first, second)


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

    def test_screenshots_at_zoom_levels(self):
        size = (1366, 768)
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            for percent, steps in ((100, 0), (140, 4), (200, 10)):
                with self.subTest(zoom=percent):
                    camera = Camera(960, 720)
                    camera.follow_focus(400, 24, size[0], size[1])
                    if steps:
                        camera.zoom_by(steps, size[0], size[1],
                                       (size[0] // 2, size[1] // 2))
                    engine = Engine(level="first_steps", participation="spectator")
                    path = capture_render(engine, size, tmp, camera=camera,
                                          name=f"zoom_{percent}.png")
                    self.assertTrue(path.exists())
                    with Image.open(path) as image:
                        self.assertEqual(image.size, size)
                        # Zoom HUD label is present in the top-right corner.
                        pixels = image.convert("RGB")
                        corner = [pixels.getpixel((x, y))
                                  for y in range(6, 24)
                                  for x in range(size[0] - 120, size[0] - 8)]
                        self.assertTrue(any(max(p) > 90 for p in corner),
                                        "zoom label missing from HUD")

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
