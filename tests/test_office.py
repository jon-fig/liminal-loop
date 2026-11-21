import json
import shutil
import tempfile
import unittest
from pathlib import Path

from liminal_loop.simulation.engine import Door, Engine, Puzzle, ROOT
from liminal_loop.world.grid import distance, shortest_path
from liminal_loop.world.map_loader import load_map


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine()

    def move(self, target):
        return self.e.act("jay", {"action": "move_to", "target": target})

    def walk(self, target):
        # Drive the existing manual stepping controls along an Overseer-selected route.
        route = shortest_path(self.e.positions["jay"], target, self.e.passable)
        self.assertIsNotNone(route)
        visited = []
        for step in route:
            before = self.e.positions["jay"]
            result = self.move(step)
            self.assertTrue(result.ok, result)
            pos = self.e.positions["jay"]
            self.assertEqual(distance(before, pos), 1)
            self.assertTrue(self.e.map.floor(pos))
            self.assertNotIn(pos, visited)
            visited.append(pos)
        return visited

    def use(self, key, verb="interact"):
        return self.e.act("jay", {"action": verb, "object_id": key})

    def test_map_and_spawn_validation(self):
        self.assertTrue(self.e.map.atlas.is_file())
        self.assertEqual(len(set(self.e.positions.values())), 3)
        with tempfile.TemporaryDirectory() as tmp:
            assets = Path(tmp) / "assets"
            shutil.copytree(ROOT / "assets", assets)
            path = assets / "maps/office.tmj"
            data = json.loads(path.read_text())
            objects = data["layers"][-1]["objects"]
            objects[1]["x"], objects[1]["y"] = objects[0]["x"], objects[0]["y"]
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "distinct walkable"):
                load_map(path)
            data["layers"][0]["data"].pop()
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "tile data"):
                load_map(path)

    def test_collisions(self):
        start = self.e.positions["jay"]
        for goal in [(5,12), (13,9), (8,14), (-1,0), (30,3)]:
            self.assertFalse(self.move(goal).ok)
            self.assertEqual(start, self.e.positions["jay"])

    def test_fixture_tile_resolves_to_an_inspection(self):
        result = self.move((9, 8))
        self.assertTrue(result.ok)
        self.assertIn("eden_painting", self.e.notes["jay"])
        self.assertEqual(self.e.positions["jay"], (9, 9))

    def test_hallway_route(self):
        route = self.walk((35,4))
        self.assertTrue(any(x==19 and y>=13 for x,y in route))
        self.assertTrue(any(x==25 and y<=8 for x,y in route))

    def test_doors_control_sight_and_passage_independently(self):
        self.walk((30,4))
        self.assertFalse(self.use("left").ok)
        self.assertNotIn((30,2), self.e.visible("jay"))
        self.e.unlock()
        self.assertEqual(set(self.e.doors.values()), {Door.CLOSED})
        self.assertFalse(self.move((30,2)).ok)
        self.assertNotIn((30,2), self.e.visible("jay"))
        self.assertTrue(self.use("left").ok)
        self.assertEqual(self.e.doors["right"], Door.CLOSED)
        self.assertIn((30,2), self.e.visible("jay"))
        self.walk((30,3))
        self.assertFalse(self.use("left").ok)
        self.walk((30,4))
        self.assertTrue(self.use("left").ok)
        self.assertNotIn((30,2), self.e.visible("jay"))
        self.assertTrue(self.use("left").ok)
        self.walk((30,2))
        self.assertEqual(self.e.escaped["jay"]["exit"], "left")
        self.assertFalse(self.use("left").ok)

    def test_wall_hides_document_in_adjacent_office(self):
        self.walk((21, 10))
        record = self.e.map.fixtures["release_record"]
        self.assertLess(distance(self.e.positions["jay"], record.pos), self.e.config["vision_radius"])
        self.assertNotIn(record.id, [obj["id"] for obj in self.e.observe("jay")["objects"]])
        self.walk((17, 12))
        self.assertIn(record.id, [obj["id"] for obj in self.e.observe("jay")["objects"]])

    def test_vision_radius_and_wall(self):
        self.walk((29,4))
        self.assertNotIn((30,2), self.e.visible("jay"))
        self.e.profiles["jay"]["vision_radius"] = 1
        self.assertEqual(len(self.e.visible("jay")), 5)
        self.assertNotIn("mark", self.e.observe("jay")["agents"])
        self.assertFalse(self.e.observe("jay")["objects"])

    def test_inspect_and_reset(self):
        spawns = self.e.positions.copy()
        self.assertFalse(self.use("release_record","inspect").ok)
        for pos, key in [((9,9),"eden_painting"), ((15,10),"release_record"), ((22,6),"metal_wings")]:
            self.walk(pos)
            info = self.use(key,"inspect").observation
            self.assertEqual(info["id"], key)
            self.assertTrue(all(info[k] for k in ("name","description","content")))
            self.assertEqual(self.e.notes["jay"][key],info["content"])
        self.walk((30,4))
        self.e.unlock()
        self.use("left")
        self.assertTrue(self.e.puzzle.signals)
        self.e.reset()
        self.assertEqual(self.e.positions, spawns)
        self.assertFalse(self.e.puzzle.signals)
        self.assertEqual(set(self.e.doors.values()), {Door.LOCKED})
        self.assertEqual(set(self.e.notes["jay"]), {"eden_painting","metal_wings","release_record"})
        self.assertFalse(self.e.notes["mark"])

    def test_puzzle_hook_and_scheduler(self):
        class ResetOnSignal(Puzzle):
            def on_action(self, agent, action, result):
                if action["action"] == "speak" and result.ok:
                    return "reset"
        sim = Engine(puzzle_type=ResetOnSignal)
        self.assertEqual(list(sim.advance({"jay":{"action":"speak","message":"yes"}})), ["jay"])
        self.assertEqual(sim.cycle, 2)

    def test_deterministic_and_private(self):
        other = Engine()
        for _ in range(20):
            self.e.advance()
            other.advance()
        self.assertEqual(list(self.e.events), list(other.events))
        self.assertEqual(len(set(self.e.positions.values())),3)
        self.assertNotIn("events", self.e.observe("jay"))
        self.assertFalse(self.e.act("jay", {"action":"move_to","target":"bad"}).ok)
