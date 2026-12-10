"""Permanent regression tests for the Round 7 graphical acceptance corrections.

Covers the Overseer memory assumption, consistent character proportions,
resolution-independent presentation, participation/control-mode clarity and
deterministic simulation under presentation changes.  Graphical tests use the
Pygame dummy video driver and execute real rendering iterations of the
crossing viewer; they are *not* a substitute for live graphical acceptance.
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PIL import Image

import pygame as pg

from liminal_loop.crossing.animation import SPRITE_ROOT, SpriteBank
from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.viewer import fit_viewport, run, session_mode_label


FRAMES = ("idle_0", "idle_1", "walk_0", "walk_1", "walk_2", "walk_3",
          "jump", "fall", "land")


def _render_iterations(engine, count=4, resize_to=None):
    """Run the real crossing viewer for ``count`` frames under the dummy driver."""
    pg.init()
    frames = []
    original_flip = pg.display.flip

    def flip():
        frames.append(1)
        if resize_to and len(frames) == 2:
            pg.event.post(pg.event.Event(pg.VIDEORESIZE, w=resize_to[0], h=resize_to[1]))
        if len(frames) >= count:
            pg.event.post(pg.event.Event(pg.QUIT))
        return original_flip()

    pg.display.flip = flip
    try:
        run(engine)
    finally:
        pg.display.flip = original_flip
        pg.quit()
    return len(frames)


class OverseerMemoryRegression(unittest.TestCase):
    def test_autonomous_memory_never_contains_overseer(self):
        for mode, expected in (("solo", []), ("cooperative", ["jay", "mark", "stan"]),
                               ("spectator", ["jay", "mark", "stan"])):
            with self.subTest(mode=mode):
                engine = Engine(level="first_steps", participation=mode)
                self.assertEqual(sorted(engine.agent_memories), sorted(expected))
                self.assertNotIn("overseer", engine.agent_memories)
                engine.new_session()
                self.assertEqual(sorted(engine.agent_memories), sorted(expected))
                self.assertNotIn("overseer", engine.agent_memories)
                self.assertEqual(engine.memory, engine.agent_memories)

    def test_graphical_iterations_all_participation_modes(self):
        for mode in ("solo", "cooperative", "spectator"):
            with self.subTest(mode=mode):
                engine = Engine(level="first_steps", participation=mode)
                rendered = _render_iterations(engine, count=4)
                self.assertGreaterEqual(rendered, 4)

    def test_graphical_iterations_with_window_resize(self):
        engine = Engine(level="first_steps", participation="spectator")
        rendered = _render_iterations(engine, count=5, resize_to=(1024, 768))
        self.assertGreaterEqual(rendered, 5)

    def test_solo_mode_requires_no_provider_requests(self):
        engine = Engine(level="first_steps", participation="solo")
        _render_iterations(engine, count=3)
        status = engine.status()
        self.assertEqual(status["llm"]["requests"], 0)
        self.assertEqual(engine.controllers, {})

    def test_cooperative_human_turns_with_offline_controllers(self):
        engine = Engine(level="first_steps", participation="cooperative")
        scheduler = engine.scheduler
        scheduler.start()
        # Drive decisions until the human Overseer's turn is reached.
        for _ in range(12):
            scheduler.step_decision()
            if scheduler.waiting_for_human:
                break
        self.assertTrue(scheduler.waiting_for_human)
        self.assertEqual(scheduler.human_turn_agent, "overseer")
        before = engine.total_decisions
        self.assertTrue(engine.submit_human_action(
            {"action": "walk", "direction": "right", "distance": 32}))
        for _ in range(30):
            engine.scheduler.update(1.0 / 60.0)
        self.assertGreater(engine.total_decisions, before)
        self.assertEqual(status_requests(engine), 0)


def status_requests(engine):
    return engine.status()["llm"]["requests"]


class ModeLabelRegression(unittest.TestCase):
    def test_labels_distinguish_five_mode_variants(self):
        spectator = Engine(level="first_steps", participation="spectator")
        solo = Engine(level="first_steps", participation="solo")
        coop = Engine(level="first_steps", participation="cooperative")

        self.assertEqual(session_mode_label(spectator, "manual"),
                         "Spectator (manual stepping)")
        self.assertEqual(session_mode_label(spectator, "auto"),
                         "Spectator (autonomous, offline controllers)")
        self.assertEqual(session_mode_label(solo, "manual"),
                         "Solo Overseer (human-controlled)")
        self.assertEqual(session_mode_label(coop, "manual"),
                         "Cooperative (turn-based, human Overseer)")

        # Simulate an LLM controller to confirm the autonomous LLM label.
        class FakeLLM:
            pass
        spectator.scheduler.set_controller("jay", FakeLLM())
        self.assertEqual(session_mode_label(spectator, "auto"),
                         "Spectator (autonomous, LLM controllers)")


class SpriteProportionRegression(unittest.TestCase):
    def _bbox(self, character, frame):
        manifest = json.loads((SPRITE_ROOT / "manifest.json").read_text(encoding="utf-8"))
        path = SPRITE_ROOT / manifest["characters"][character]["frames"][frame]
        with Image.open(path) as im:
            return im.convert("RGBA").getbbox()

    def test_idle_frames_are_static_and_proportions_consistent(self):
        for character in ("overseer", "jay", "mark", "stan"):
            with self.subTest(character=character):
                idle0 = self._bbox(character, "idle_0")
                idle1 = self._bbox(character, "idle_1")
                self.assertEqual(idle0, idle1)

                standing_heights = [idle0[3] - idle0[1]]
                for frame in ("walk_0", "walk_1", "walk_2", "walk_3"):
                    bb = self._bbox(character, frame)
                    standing_heights.append(bb[3] - bb[1])
                # All standing/walk poses share one effective height band.
                self.assertLessEqual(max(standing_heights) - min(standing_heights), 4,
                                     f"inconsistent standing proportions: {standing_heights}")

                # Feet stay aligned on the same baseline for every frame.
                for frame in FRAMES:
                    bb = self._bbox(character, frame)
                    self.assertEqual(bb[3], 60, f"{character}/{frame} foot baseline")

    def test_sprite_bank_renders_all_frames(self):
        pg.init()
        pg.display.set_mode((1, 1))
        try:
            bank = SpriteBank()
            self.assertEqual(bank.anchor_offset()[1], 45)  # 60 * 48 / 64
            for character in ("overseer", "jay", "mark", "stan"):
                for frame in FRAMES:
                    surface = bank.get_surface(character, frame, "right")
                    self.assertIsNotNone(surface)
                    self.assertEqual(surface.get_size(), (48, 48))
        finally:
            pg.quit()


class ViewportRegression(unittest.TestCase):
    def test_fit_viewport_preserves_aspect_and_centers(self):
        for window in ((640, 480), (1280, 720), (1920, 1080), (1000, 900)):
            with self.subTest(window=window):
                (x, y, w, h), scale = fit_viewport(*window)
                self.assertAlmostEqual(w / h, 4 / 3, places=3)
                self.assertLessEqual(w, window[0])
                self.assertLessEqual(h, window[1])
                self.assertEqual(x, (window[0] - w) // 2)
                self.assertEqual(y, (window[1] - h) // 2)
                self.assertAlmostEqual(scale, w / 640, places=4)

    def test_presentation_does_not_change_simulation_results(self):
        def run_headless(mode):
            engine = Engine(level="first_steps", participation=mode)
            engine.scheduler.run_headless(max_decisions=25)
            status = engine.status()
            return (status["tick"], status["total_decisions"],
                    status["agents"]["jay"]["position"] if "jay" in status["agents"] else None)

        spectator_first = run_headless("spectator")
        # Importing/using the viewer must not alter deterministic simulation.
        fit_viewport(1920, 1080)
        spectator_second = run_headless("spectator")
        self.assertEqual(spectator_first, spectator_second)


class CLIModeRegression(unittest.TestCase):
    def test_solo_cli_never_builds_llm_controllers(self):
        from unittest.mock import patch
        from liminal_loop import main as main_module

        captured = {}

        def fake_run(engine):
            captured["controllers"] = dict(engine.controllers)

        with patch.object(sys, "argv", ["liminal-loop", "--scenario", "crossing",
                                        "--participation", "solo", "--level", "first_steps",
                                        "--controller", "auto"]), \
             patch.dict(os.environ, {"LIMINAL_MODE": "llm"}), \
             patch("liminal_loop.crossing.viewer.run", fake_run):
            main_module.main()

        self.assertEqual(captured["controllers"], {})


if __name__ == "__main__":
    unittest.main()
