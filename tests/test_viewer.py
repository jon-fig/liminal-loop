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
    def test_png_atlas_loads_with_transparency(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame as pg
            from liminal_loop.rendering.viewer import Viewer

            pg.init()
            self.addCleanup(pg.quit)
            ui = Viewer(Engine())
            self.assertEqual(ui.atlas.get_at((0, 0)).a, 255)
            self.assertEqual(ui.atlas.get_at((0, 32)).a, 0)

    def test_remote_keyboard_failure_solve_both_exits_fade_and_fresh_restart(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame as pg
            from liminal_loop.rendering.viewer import Viewer

            pg.init()
            self.addCleanup(pg.quit)
            e = Engine()
            ui = Viewer(e)
            ui.screen = pg.display.set_mode((640, 480), pg.RESIZABLE)
            ui.fit()
            ui.key(pg.K_t)
            box, slots, keys = ui.terminal.layout()
            self.assertTrue(ui.screen.get_rect().contains(box))
            for i in range(6):
                ui.click(slots[i].center, 1)
                ui.click(keys[-1].center, 1)
            self.assertEqual((e.cycle, e.tick), (2, 0))
            ui.key(pg.K_RIGHT)
            ui.key(pg.K_LEFT)
            ui.draw()
            for letter in "INAGADDADAVIDA":
                ui.key(pg.key.key_code(letter.lower()))
            self.assertEqual(set(e.doors.values()), {Door.CLOSED})
            self.assertTrue(all(not m.placements for m in e.memory.values()))
            ui.key(pg.K_ESCAPE)
            self.assertIsNone(ui.terminal)
            for number, agent, x in [(pg.K_1, "jay", 30), (pg.K_2, "mark", 35), (pg.K_3, "stan", 30)]:
                e.positions[agent] = (x, 4)
                ui.key(number)
                if agent != "stan":
                    ui.key(pg.K_f)
                ui.manual(dict(action="move_to", target=(x, 3)))
                ui.manual(dict(action="move_to", target=(x, 2)))
                self.assertIn(agent, e.escaped)
            self.assertTrue(e.complete)
            with patch.object(pg.time, "get_ticks", return_value=10) as clock:
                ui.draw()
                before = ui.screen.get_at((0, 0))[0]
                clock.return_value = 450
                ui.draw()
                self.assertLess(ui.screen.get_at((0, 0))[0], before)
                clock.return_value = 1000
                ui.draw()
                self.assertEqual(tuple(ui.screen.get_at((0, 0)))[:3], (8, 13, 14))
            ui.key(pg.K_n)
            ui.key(pg.K_SPACE)
            ui.key(pg.K_i)
            ui.draw()
            self.assertTrue(ui.review_complete)
            self.assertFalse(e.scheduler.running)
            ui.key(pg.K_RETURN)
            self.assertEqual((e.cycle, e.tick), (1, 0))
            self.assertFalse(e.escaped or e.scheduler.running)

    def test_dummy_display(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame
            from liminal_loop.rendering.viewer import Viewer

            pygame.init()
            self.addCleanup(pygame.quit)
            engine = Engine()
            ui = Viewer(engine)
            ui.draw()
            original_jay = engine.positions["jay"]
            overseer_start = engine.overseer_position
            engine.scheduler.resume()
            ui.key(pygame.K_w)
            self.assertEqual(engine.positions["jay"], original_jay)
            self.assertNotEqual(engine.overseer_position, overseer_start)
            pygame.key.set_mods(pygame.KMOD_SHIFT)
            ui.key(pygame.K_w)
            pygame.key.set_mods(0)
            self.assertEqual(engine.positions["jay"], (original_jay[0], original_jay[1]-1))
            self.assertFalse(engine.scheduler.running)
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
            e.positions.update(jay=(9, 9), mark=(35, 4))
            content = e.act("jay", dict(action="inspect", object_id="eden_painting")).observation["content"]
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
