import json
import shutil
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from liminal_loop.simulation.engine import Engine, Puzzle, ROOT
from liminal_loop.world.grid import shortest_path


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine()

    def move(self, target):
        return self.e.act("jay", {"action": "move_to", "target": target})

    def test_one_action_walks_multiple_tiles(self):
        result = self.move([7, 11])
        self.assertTrue(result.ok)
        self.assertTrue(result.observation["arrived"])
        self.assertEqual(self.e.tick, 1)
        self.assertEqual(self.e.positions["jay"], (7, 11))
        self.assertTrue({(7, 13), (7, 12), (7, 11)} <= self.e.memory["jay"].visited_tiles)
        self.assertEqual(self.move((7, 11)).observation["status"], "arrived")

    def test_invalid_and_unknown_destinations_and_interactions(self):
        start = self.e.positions["jay"]
        for target in ([True, 13], "move east", (7,), {}, (30, 2), (-1, 20), (8, 14), (5, 12)):
            with self.subTest(target=target):
                self.assertFalse(self.move(target).ok)
                self.assertEqual(self.e.positions["jay"], start)
        hidden_floor = self.move((35, 4))
        hidden_wall = self.move((35, 0))
        self.assertEqual(hidden_floor, hidden_wall)
        self.assertFalse(hidden_floor.ok)
        for key in ("absent", "release_record", "left", ["eden_painting"]):
            self.assertFalse(self.e.act("jay", {"action": "inspect", "object_id": key}).ok)
        self.e.positions["jay"] = (9, 9)
        self.e.profiles["jay"]["vision_radius"] = 0
        self.assertFalse(self.e.act("jay", {"action": "interact", "object_id": "eden_painting"}).ok)
        self.assertFalse(self.e.act("jay", {}).ok)

    def test_visible_goal_cannot_use_an_unseen_detour(self):
        # A low desk lets Jay see the goal two tiles west. The only route goes out of sight.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("config", "assets"):
                shutil.copytree(ROOT/folder, root/folder)
            path = root/"config/simulation.json"
            config = json.loads(path.read_text())
            config["vision_radius"] = 2
            path.write_text(json.dumps(config))
            path = root/config["map"]
            board = json.loads(path.read_text())
            layers = {layer["name"]: layer for layer in board["layers"]}
            index = 14*board["width"] + 6
            layers["Furniture"]["data"][index] = self.e.map.graphics["desk"]
            layers["Collision"]["data"][index] = self.e.map.graphics["collision"]
            path.write_text(json.dumps(board))
            sim = Engine(root)
        target = (5, 14)
        self.assertIn(target, sim.observe("jay")["walkable"])
        self.assertIsNotNone(shortest_path(sim.positions["jay"], target, sim.passable))
        result = sim.act("jay", {"action": "move_to", "target": target})
        self.assertFalse(result.ok)
        self.assertEqual(result.observation["reason"], "destination_not_reachable_with_known_map")
        self.assertEqual(sim.positions["jay"], (7, 14))

    def test_unseen_change_replans_around_the_new_obstacle(self):
        self.assertIn((7, 10), self.e.memory["jay"].walkable)
        self.e.profiles["jay"]["vision_radius"] = 1
        self.e.positions.update(mark=(30, 4), stan=(35, 4))
        self.assertNotIn((7, 10), self.e.observe("jay")["tiles"])
        # A previously open cell changed while out of sight. The first step is still taken.
        self.e.map.layers["Collision"][12*self.e.map.width+7] = self.e.map.graphics["collision"]
        result = self.move((7, 10))
        self.assertEqual(result.observation["status"], "arrived")
        self.assertEqual(self.e.positions["jay"], (7, 10))
        self.assertNotIn((7, 12), self.e.memory["jay"].walkable)
        # The engine rerouted inside the same decision instead of asking again.
        self.assertEqual(result.observation["goal"], None)
        self.assertEqual(self.e.tick, 1)

    def test_newly_visible_document_is_learned_without_interruption(self):
        self.assertNotIn("release_record", self.e.memory["jay"].locations)
        target = (13, 11)
        result = self.move(target)
        self.assertTrue(result.ok)
        self.assertTrue(result.observation["arrived"])
        self.assertEqual(result.observation["status"], "arrived")
        ctx = self.e.context("jay")
        self.assertIn("release_record", {o["id"] for o in ctx.observation["objects"]})
        self.assertIn("release_record", ctx.knowledge["locations"])
        self.assertNotIn("release_record", ctx.knowledge["documents"])
        self.assertIn(target, self.e.memory["jay"].visited_tiles)

    def test_crossing_threshold_records_room_for_actor_only(self):
        self.e.positions["jay"] = (17, 14)
        result = self.move((20, 14))
        self.assertEqual(result.observation["status"], "arrived")
        self.assertEqual(self.e.positions["jay"], (20, 14))
        self.assertEqual(self.e.observe("jay")["room"], "corridor")
        self.assertEqual(self.e.memory["jay"].visited_rooms, ["starting_office", "corridor"])
        self.assertEqual(self.e.memory["mark"].visited_rooms, ["starting_office"])


class ScriptedController:
    def __init__(self, action, calls):
        self.action = action
        self.calls = calls

    def decide(self, context):
        self.calls.append(context)
        return self.action


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.e = Engine(controllers={
            "jay": ScriptedController({"action": "move_to", "target": (7, 11)}, self.calls),
            "mark": ScriptedController({"action": "speak", "message": "Here."}, self.calls),
            "stan": ScriptedController({"action": "wait"}, self.calls),
        })
        self.scheduler = self.e.scheduler

    def test_turns_are_sequential_and_observations_follow_previous_actions(self):
        self.scheduler.step_decision()
        self.assertEqual(self.e.positions["jay"], (7, 11))
        self.scheduler.step_decision()
        self.assertEqual(self.calls[1].observation["agents"]["jay"], (7, 11))
        self.scheduler.step_decision()
        self.assertEqual([c.identity["id"] for c in self.calls], ["jay", "mark", "stan"])
        self.assertIn("Here.", json.dumps(self.calls[2].observation["recent_events"]))
        self.assertEqual(self.scheduler.next_agent, "jay")
        self.assertEqual(self.e.tick, 3)

    def test_exploration_preferences_change_with_private_experience(self):
        from liminal_loop.simulation.controller import DeterministicController

        policy = DeterministicController()
        targets = []
        for actor in ("jay", "mark"):
            ctx = self.e.context(actor)
            ground = [(0, 0), (-1, 0), (1, 0)]
            ctx.observation.update(position=(0, 0), walkable=ground, objects=[], agents={"stan": (2, 0)})
            ctx.knowledge.update(walkable=ground, visited_tiles=[(0, 0)])
            targets.append(policy.decide(ctx)["target"])
            if actor == "jay":
                ctx.observation["recent_events"] = [
                    dict(kind="speech", speaker="stan", message=str(i)) for i in range(3)
                ]
                self.assertEqual(policy.decide(ctx)["target"], (1, 0))
        self.assertEqual(targets, [(-1, 0), (1, 0)])

    def test_pause_resume_step_and_in_flight_destination(self):
        s = self.scheduler
        s.update(30)
        self.assertEqual(self.e.tick, 0)
        s.resume()
        s.update(s.interval)
        self.assertEqual(self.e.positions["jay"], (7, 13))
        activity = self.e.activity["jay"]
        self.assertEqual((activity.state, activity.destination), ("Moving", (7, 11)))
        self.assertEqual(activity.last_action["action"], "move_to")
        s.pause()
        s.update(30)
        self.assertEqual(self.e.positions["jay"], (7, 13))
        actor, result = s.step_decision()
        self.assertEqual(actor, "jay")
        self.assertTrue(result.observation["arrived"])
        self.assertIsNone(activity.destination)
        self.assertEqual(len(self.calls), 1)
        s.resume()
        s.update(s.interval)
        self.assertEqual([c.identity["id"] for c in self.calls], ["jay", "mark"])
        s.pause()
        s.step_decision()
        self.assertEqual(self.e.tick, 3)
        self.assertFalse(s.running)

    def test_reset_cancels_active_route_and_selects_first_agent(self):
        self.scheduler.pulse()
        self.assertIsNotNone(self.e.movement)
        self.e.reset()
        self.assertIsNone(self.e.movement)
        self.assertIsNone(self.e.activity["jay"].destination)
        self.assertIsNone(self.e.activity["jay"].last_action)
        self.assertEqual(self.scheduler.next_agent, "jay")
        self.assertEqual(self.e.positions["jay"], (7, 14))

    def test_frame_partition_does_not_change_decisions(self):
        other = Engine(controllers=self.e.controllers)
        for engine in (self.e, other):
            engine.scheduler.resume()
        self.scheduler.update(3)
        for _ in range(90):
            other.scheduler.update(1/30)
        self.assertEqual(self.e.tick, other.tick)
        self.assertEqual(self.e.positions, other.positions)
        self.assertEqual(self.e.conversation, other.conversation)
        self.assertEqual(asdict(self.e.activity["jay"]), asdict(other.activity["jay"]))

    def test_puzzle_reset_keeps_independent_clock_advancing(self):
        class ResetOnWait(Puzzle):
            def on_action(self, agent, action, result):
                if action["action"] == "wait":
                    return "reset"

        sim = Engine(puzzle_type=ResetOnWait, controllers={"jay": ScriptedController({"action": "wait"}, [])})
        sim.scheduler.resume()
        sim.scheduler.update(3 * sim.scheduler.interval)
        self.assertEqual((sim.tick, sim.cycle), (3, 4))
        self.assertEqual(sim.scheduler.next_agent, "jay")
