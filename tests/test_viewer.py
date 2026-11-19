"""Exercise the operator entry points using SDL's in-memory display."""
import importlib.util
import json
import os
import unittest
from copy import deepcopy
from dataclasses import asdict
from unittest.mock import patch

from liminal_loop.simulation.engine import Door, Engine


@unittest.skipUnless(importlib.util.find_spec("pygame"), "Pygame is required for the viewer")
class ViewerTest(unittest.TestCase):
    def test_dummy_display(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame
            from liminal_loop.rendering.viewer import Viewer

            pygame.init()
            self.addCleanup(pygame.quit)
            engine = Engine()
            ui = Viewer(engine)
            ui.draw()
            ui.key(pygame.K_w)
            self.assertEqual(engine.positions["jay"], (7, 13))
            for key in (pygame.K_TAB, pygame.K_F3, pygame.K_v, pygame.K_EQUALS,
                        pygame.K_h, pygame.K_u):
                ui.key(key)
            ui.draw()
            self.assertEqual(ui.agent, "mark")
            self.assertEqual(set(engine.doors.values()), {Door.CLOSED})
            ui.key(pygame.K_r)
            self.assertEqual(set(engine.doors.values()), {Door.LOCKED})

    def test_inspector_works_at_640x480_without_changing_agent_knowledge(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame
            from liminal_loop.rendering.inspector import TABS, sections
            from liminal_loop.rendering.viewer import Viewer

            pygame.init()
            self.addCleanup(pygame.quit)
            e = Engine()
            e.positions.update(jay=(5, 11), mark=(35, 4))
            content = e.act("jay", dict(action="inspect", object_id="letter")).observation["content"]
            e.act("jay", dict(action="speak", message="Jay's private test message"))
            mark = e.context("mark")
            before = deepcopy((e.memory, e.recent, e.conversation, e.positions, e.doors, e.tick))
            ui = Viewer(e)
            ui.screen = pygame.display.set_mode((640, 480), pygame.RESIZABLE)
            ui.fit()
            self.assertGreater(ui.area.w, ui.panel.w)
            # View Jay's evidence as the Overseer, then inspect Mark and the office log.
            self.assertIn(content, str(sections(e, "jay", ui.observation(), "Knowledge")))
            mark_button = ui.inspector.buttons(ui.panel, 3, 27, 3)[1]
            ui.click(mark_button.center, 1)
            self.assertEqual(ui.agent, "mark")
            scale = ui.scale
            for tab in TABS:
                ui.draw()
                data = str(sections(e, ui.agent, ui.observation(), tab))
                if tab == "Office":
                    self.assertIn("Jay's private test message", data)
                    self.assertIn(content, data)
                else:
                    self.assertNotIn("Jay's private test message", data)
                    self.assertNotIn(content, data)
                if tab == "Perception":
                    ui.wheel(-3, ui.panel.center)
                    ui.draw()
                    self.assertGreater(ui.inspector.scroll, 0)
                    self.assertEqual(ui.scale, scale)
                ui.key(pygame.K_RIGHTBRACKET)
            ui.click(ui.toggle_rect.center, 1)
            self.assertEqual(ui.area.width, 640)
            ui.draw()
            self.assertEqual((e.memory, e.recent, e.conversation, e.positions, e.doors, e.tick), before)
            self.assertEqual(e.context("mark"), mark)
            self.assertNotIn(content, json.dumps(asdict(mark)))
            ui.key(pygame.K_SPACE)
            self.assertTrue(e.scheduler.running)
            ui.key(pygame.K_n)
            self.assertFalse(e.scheduler.running)
            self.assertEqual(e.tick, before[-1]+1)

    def test_overlay_pixels_follow_the_agent_view_through_a_door(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame
            from liminal_loop.rendering.viewer import Viewer

            pygame.init()
            self.addCleanup(pygame.quit)
            e = Engine()
            e.positions["jay"] = (30, 4)
            ui = Viewer(e)
            e.unlock()
            ui.key(pygame.K_v)
            ui.draw()
            self.assertEqual(set(ui.observation()["tiles"]), e.visible("jay"))
            self.assertNotIn((30, 2), ui.observation()["tiles"])
            center = pygame.Vector2(30.5, 2.5)*e.map.size
            pixel = pygame.Vector2(ui.area.center)+(center-ui.center)*ui.scale
            def luminance():
                return sum(ui.screen.get_at((int(pixel.x), int(pixel.y)))[:3])
            dimmed = luminance()
            ui.key(pygame.K_f)
            ui.draw()
            self.assertEqual(e.doors["left"], Door.OPEN)
            self.assertIn((30, 2), ui.observation()["tiles"])
            self.assertGreater(luminance(), dimmed)
