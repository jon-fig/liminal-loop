"""Round 7 tests: sprite assets, animation state machine, menu config, and CLI compatibility."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from PIL import Image

from liminal_loop.crossing.animation import AnimationState, SPRITE_ROOT, SpriteBank
from liminal_loop.crossing.engine import Engine
from liminal_loop.menu import HorizontalLoopConfig, validate_horizontal_loop_config


class Round7AssetTests(unittest.TestCase):
    def test_production_sprite_assets_and_manifest_integrity(self):
        manifest_path = SPRITE_ROOT / "manifest.json"
        self.assertTrue(manifest_path.exists())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["frame_size"], [64, 64])
        expected_frames = ["idle_0", "idle_1", "walk_0", "walk_1", "walk_2", "walk_3", "jump", "fall", "land"]
        self.assertEqual(manifest["frame_order"], expected_frames)

        for char_id in ("overseer", "jay", "mark", "stan"):
            self.assertIn(char_id, manifest["characters"])
            frames = manifest["characters"][char_id]["frames"]
            for fname in expected_frames:
                self.assertIn(fname, frames)
                fpath = SPRITE_ROOT / frames[fname]
                self.assertTrue(fpath.exists(), f"Missing sprite: {fpath}")
                with Image.open(fpath) as im:
                    self.assertEqual(im.format, "PNG")
                    self.assertEqual(im.size, (64, 64))
                    self.assertEqual(im.mode, "RGBA")


class Round7AnimationTests(unittest.TestCase):
    def test_animation_state_selection_facing_landing_and_reset(self):
        anim = AnimationState()
        self.assertEqual(anim.update(0.1, vx=0.0, vy=0.0, on_ground=True), "idle_0")
        self.assertEqual(anim.facing, "right")

        # Walking left updates facing and cycles walk frames.
        f_walk = anim.update(0.1, vx=-50.0, vy=0.0, on_ground=True)
        self.assertEqual(f_walk, "walk_0")
        self.assertEqual(anim.facing, "left")

        # Stopping preserves last meaningful facing direction.
        anim.update(0.1, vx=0.0, vy=0.0, on_ground=True)
        self.assertEqual(anim.facing, "left")

        # Airborne ascent -> jump, descent -> fall.
        self.assertEqual(anim.update(0.05, vx=0.0, vy=-120.0, on_ground=False), "jump")
        self.assertEqual(anim.update(0.05, vx=0.0, vy=80.0, on_ground=False), "fall")

        # Landing triggers land once, then returns to idle.
        self.assertEqual(anim.update(0.02, vx=0.0, vy=0.0, on_ground=True), "land")
        anim.update(0.15, vx=0.0, vy=0.0, on_ground=True)
        self.assertEqual(anim.update(0.01, vx=0.0, vy=0.0, on_ground=True), "idle_0")

        # Reset clears facing and state.
        anim.reset()
        self.assertEqual(anim.facing, "right")
        self.assertEqual(anim.state, "idle")

    def test_sprite_bank_dummy_driver_flip_and_physics_independence(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame as pg
        pg.init()
        pg.display.set_mode((1, 1))
        try:
            bank = SpriteBank()
            right = bank.get_surface("overseer", "idle_0", "right")
            left = bank.get_surface("overseer", "idle_0", "left")
            self.assertIsNotNone(right)
            self.assertIsNotNone(left)
            self.assertEqual(right.get_size(), (bank.display_size, bank.display_size))
            self.assertEqual(left.get_size(), (bank.display_size, bank.display_size))
        finally:
            pg.quit()

        # Physics independence: updating AnimationState does not touch Engine.
        engine = Engine(level="first_steps", participation="spectator")
        x_before = engine.agents["jay"].x
        anim = AnimationState()
        anim.update(0.5, vx=100.0, vy=0.0, on_ground=True)
        self.assertEqual(engine.agents["jay"].x, x_before)


class Round7MenuAndCLITests(unittest.TestCase):
    def test_menu_config_validation(self):
        ok, err = validate_horizontal_loop_config(HorizontalLoopConfig())
        self.assertTrue(ok, err)

        # Common Ground does not support solo mode.
        bad_cfg = HorizontalLoopConfig(participation="solo", level="common_ground")
        ok2, err2 = validate_horizontal_loop_config(bad_cfg)
        self.assertFalse(ok2)
        self.assertIn("solo", err2.lower())

    def test_cli_crossing_and_horizontal_loop_headless_compatibility(self):
        for flag in ("crossing", "horizontal-loop"):
            proc = subprocess.run(
                [sys.executable, "-m", "liminal_loop.main", "--scenario", flag, "--headless", "10", "--offline"],
                capture_output=True, text=True, check=True,
            )
            data = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(data["level"], "First Steps")

        # Default headless without --scenario runs Registry Annex (forced offline).
        env_offline = {**os.environ, "LIMINAL_MODE": "offline"}
        proc_reg = subprocess.run(
            [sys.executable, "-m", "liminal_loop.main", "--headless", "2", "--offline"],
            capture_output=True, text=True, check=True, env=env_offline,
        )
        data_reg = json.loads(proc_reg.stdout.strip().splitlines()[-1])
        self.assertIn("positions", data_reg)


if __name__ == "__main__":
    unittest.main()
