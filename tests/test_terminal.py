import json
import unittest
from copy import deepcopy

from liminal_loop.simulation.engine import Door, Engine
from liminal_loop.simulation.memory import InMemoryStore
from liminal_loop.world.grid import neighbors, routes_from, shortest_path


TITLE = "IN-A-GADDA-DA-VIDA"
BLANK = "__-_-_____-__-____"
TERMINAL = "hangman_terminal"


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryStore()
        self.e = Engine(memory_store=self.store)

    def place(self, agent, data):
        return self.e.act(agent, dict(action="interact", object_id=TERMINAL, input=data))

    def walk(self, agent, target):
        route = shortest_path(self.e.positions[agent], target, self.e.passable)
        self.assertIsNotNone(route)
        for step in route:
            result = self.e.act(agent, dict(action="move_to", target=step))
            self.assertTrue(result.ok, result)
            self.assertEqual(self.e.positions[agent], step)
        return result if route else None

    def test_map_has_three_clues_and_terminal_reachable_from_every_spawn(self):
        e = self.e
        clues = {k for k, o in e.objects.items() if "content" in o}
        self.assertEqual(clues, {"eden_painting", "release_record", "metal_wings"})
        self.assertIn("Garden of Eden", e.objects["eden_painting"]["description"])
        self.assertEqual(e.objects["release_record"]["content"], "June 14, 1968")
        self.assertNotIn(TITLE, json.dumps(e.objects).upper())
        for agent in e.profiles:
            reachable = routes_from(e.positions[agent], e.passable)
            for key in clues | {TERMINAL}:
                self.assertTrue(set(neighbors(e.map.fixtures[key].pos)).intersection(reachable))
            self.assertTrue(e.exit_at.keys().isdisjoint(reachable))
        self.assertEqual(e.exit_at, {(30, 2): "left", (35, 2): "right"})

    def test_indexing_keyboard_and_no_charge_for_invalid_filled_or_repeated(self):
        e = self.e
        self.assertEqual(e.puzzle.public()["pattern"], BLANK)
        self.assertEqual(e.puzzle.public()["letters"], list("ADGINV"))
        self.assertFalse(self.place("jay", dict(slot=0, letter="I")).ok)
        self.assertFalse(e.attempts)
        e.positions["jay"] = (32, 4)
        for malformed in (None, [], 0, {}, {"slot": 2}, {"letter": "A"},
                          dict(slot=True, letter="N"), dict(slot="0", letter="I"),
                          dict(slot=2.0, letter="A"), dict(slot=-1, letter="I"), dict(slot=14, letter="A"),
                          dict(slot=0, letter="i"), dict(slot=0, letter="X"), dict(slot=0, letter=[]),
                          dict(slot=0, letter="I", extra=1)):
            with self.subTest(data=malformed):
                self.assertEqual(self.place("jay", malformed).observation["outcome"], "invalid")
        self.assertEqual(e.puzzle.public()["mistakes_remaining"], 6)
        for data, outcome in [(dict(slot=2, letter="V"), "incorrect"), (dict(slot=2, letter="V"), "repeat"),
                              (dict(slot=2, letter="A"), "correct"), (dict(slot=2, letter="D"), "filled")]:
            self.assertEqual(self.place("jay", data).observation["outcome"], outcome)
        self.assertEqual(e.puzzle.public()["pattern"], "__-A-_____-__-____")
        self.assertEqual(e.puzzle.public()["mistakes_remaining"], 5)
        self.assertEqual(e.placement_totals, dict(correct=1, incorrect=1))
        self.assertEqual(e.placed_by, {2: "jay"})

    def test_public_display_private_attempts_and_speech(self):
        e = self.e
        e.positions["jay"] = (32, 4)
        self.place("jay", dict(slot=0, letter="I"))
        self.place("jay", dict(slot=1, letter="V"))
        self.assertFalse(e.memory["mark"].placements)
        self.assertNotIn(TERMINAL, json.dumps(e.context("mark").observation))
        e.positions.update(jay=(31, 4), mark=(32, 4))
        snapshot = next(o["terminal"] for o in e.observe("mark")["objects"] if o["id"] == TERMINAL)
        self.assertEqual(snapshot["correct"], {0: "I"})
        self.assertFalse({"actor", "placed_by", "wrong", "attempts", "answer"} & snapshot.keys())
        e.act("mark", dict(action="inspect", object_id=TERMINAL))
        self.assertEqual(e.memory["mark"].inspected_slots, {0: "I"})
        self.assertEqual(self.place("mark", dict(slot=1, letter="V")).observation["outcome"], "repeat")
        self.assertEqual(e.memory["mark"].placements, {(0, "I"): True, (1, "V"): False})
        e.act("jay", dict(action="speak", message="The first slot accepted I."))
        e.reset()
        self.assertIn("first slot accepted", str(e.memory["mark"].heard))
        self.assertFalse(e.memory["stan"].heard)
        self.assertEqual(e.memory["mark"].inspected_slots, {0: "I"})
        self.assertFalse(e.memory["stan"].placements)

    def test_sixth_fault_records_current_cycle_and_retains_only_individual_discoveries(self):
        e = self.e
        starts = e.positions.copy()
        self.walk("jay", (9, 9))
        e.act("jay", dict(action="inspect", object_id="eden_painting"))
        self.walk("jay", (32, 4))
        self.place("jay", dict(slot=0, letter="I"))
        e.unlock()
        for slot in (1, 2, 3, 4, 5, 6):
            feedback = self.place("jay", dict(slot=slot, letter="V")).observation
        self.assertEqual((feedback["status"], feedback["mistakes_remaining"]), ("failed", 0))
        self.assertEqual((e.cycle, e.positions, e.scheduler.next_agent), (2, starts, "jay"))
        self.assertEqual(e.puzzle.public()["pattern"], BLANK)
        self.assertEqual(set(e.doors.values()), {Door.LOCKED})
        self.assertFalse(e.escaped)
        self.assertIsNone(e.movement)
        record, = e.cycle_history
        self.assertEqual((record["cycle"], record["status"], record["placed_by"]), (1, "failed", {0: "jay"}))
        self.assertEqual(len(record["wrong"]), 6)
        self.assertEqual(e.attempts[-1]["actor"], "jay")
        self.assertTrue(e.memory["jay"].placements[0, "I"])
        self.assertFalse(e.memory["jay"].placements[6, "V"])
        self.assertIn("eden_painting", e.memory["jay"].documents)
        self.assertFalse(e.memory["mark"].documents)
        self.assertFalse(e.memory["mark"].placements)
        self.assertFalse(e.memory["stan"].placements)
        restored = Engine(memory_store=self.store)
        self.assertEqual(restored.memory["jay"].placements, e.memory["jay"].placements)
        self.assertIsNone(e.context("jay").last_result)
        self.assertEqual(e.placement_totals, dict(correct=1, incorrect=6))

    def test_three_agents_solve_walk_both_exits_and_restart(self):
        e = self.e
        answer = TITLE.replace("-", "")
        for agent, start, stop, park in [("jay", 0, 5, (29, 8)), ("mark", 5, 10, (34, 8)),
                                        ("stan", 10, 14, (33, 6))]:
            self.walk(agent, (32, 4))
            before = e.positions.copy()
            for slot in range(start, stop):
                self.assertTrue(self.place(agent, dict(slot=slot, letter=answer[slot])).ok)
            self.assertEqual(e.positions, before)
            self.walk(agent, park)
        self.assertEqual(e.puzzle.public()["pattern"], TITLE)
        self.assertEqual(set(e.doors.values()), {Door.CLOSED})
        self.assertEqual(e.cycle_history[-1]["status"], "solved")
        self.assertEqual(set(e.placed_by.values()), set(e.profiles))
        self.assertEqual(e.placement_totals, dict(correct=14, incorrect=0))
        self.assertFalse(e.escaped)
        self.assertTrue(any(ev["kind"] == "terminal" for ev in e.recent["stan"]))

        waits = {a: {"action": "wait"} for a in e.profiles}
        for agent, door, x in [("jay", "left", 30), ("mark", "right", 35), ("stan", "left", 30)]:
            self.walk(agent, (x, 4))
            if e.doors[door] == Door.CLOSED:
                self.assertTrue(e.act(agent, dict(action="interact", object_id=door)).ok)
            self.walk(agent, (x, 3))
            self.assertNotIn(agent, e.escaped)
            result = self.walk(agent, (x, 2))
            self.assertEqual(result.observation["status"], "escaped")
            self.assertEqual(e.escaped[agent], dict(exit=door, cycle=1, decision=e.tick))
            self.assertTrue(e.passable((x, 2)))
            tick = e.tick
            self.assertFalse(e.act(agent, dict(action="speak", message="Still here")).ok)
            self.assertFalse(e.act(agent, dict(action="move_to", target=(x, 3))).ok)
            self.assertFalse(e.act(agent, dict(action="interact", object_id=door)).ok)
            self.assertEqual(e.tick, tick)
            if agent != "stan":
                self.assertFalse(e.complete)
                frozen = deepcopy(e.context(agent))
                self.assertEqual(set(e.advance(waits)), e.profiles.keys()-e.escaped.keys())
                self.assertEqual(frozen, e.context(agent))
        self.assertTrue(e.complete)
        e.scheduler.resume()
        e.scheduler.update(30)
        self.assertIsNone(e.scheduler.step_decision())
        self.assertEqual(e.tick, tick)
        self.assertFalse(e.scheduler.running)
        self.assertEqual(e.summary()["placements"]["correct"], 14)
        e.restart_experiment()
        self.assertEqual((e.tick, e.cycle, e.scheduler.next_agent), (0, 1, "jay"))
        self.assertFalse(e.complete or e.escaped or e.attempts or e.cycle_history)
        self.assertEqual(e.puzzle.public()["pattern"], BLANK)
        self.assertFalse(any(m.placements for m in e.memory.values()))
        self.assertFalse(e.placement_totals["correct"])
        self.assertEqual(e.positions, {a: e.map.fixtures[a].pos for a in e.profiles})

    def test_overseer_finishing_letter_releases_both_locks(self):
        e = self.e
        answer = TITLE.replace("-", "")
        for slot, letter in enumerate(answer[:-1]):
            self.assertTrue(e.overseer_place(slot, letter).ok)
        self.assertEqual(set(e.doors.values()), {Door.LOCKED})
        self.assertTrue(e.overseer_place(13, answer[-1]).ok)
        self.assertEqual(set(e.doors.values()), {Door.CLOSED})

    def test_overseer_fault_reset_cancels_route_without_spending_a_turn(self):
        e = self.e
        for slot in (0, 1, 2, 3, 4):
            e.overseer_place(slot, "V")
        e.scheduler.pulse({"jay": dict(action="move_to", target=(7, 11))})
        self.assertIsNotNone(e.movement)
        e.overseer_place(5, "V")
        self.assertEqual((e.cycle, e.tick), (2, 1))
        self.assertFalse(e.movement)
        self.assertEqual({a["actor"] for a in e.attempts}, {"overseer"})
        self.assertTrue(all(not m.placements for m in e.memory.values()))
