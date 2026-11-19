import json
import unittest
from copy import deepcopy
from dataclasses import asdict

from liminal_loop.simulation.engine import Engine
from liminal_loop.simulation.memory import InMemoryStore


class PerceptionTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryStore()
        self.e = Engine(memory_store=self.store)

    def test_profiles_and_private_identity(self):
        self.assertEqual(list(self.e.positions), ["jay", "mark", "stan"])
        self.assertEqual(list(self.e.positions.values()), [(7, 14), (8, 14), (9, 14)])
        for actor, gender in [("jay", "Female"), ("mark", "Male"), ("stan", "Male")]:
            identity = self.e.context(actor).identity
            self.assertEqual((identity["id"], identity["name"], identity["gender"]), (actor, actor.title(), gender))
            self.assertEqual(set(identity["personality"]), {"summary", "strengths", "weaknesses", "tendencies", "adaptability"})
            self.assertNotIn("color", identity)
        self.assertEqual(len({p["preferences"]["company"] for p in self.e.profiles.values()}), 3)

    def test_circular_radius_blocks_tall_objects_but_transmits_over_desks(self):
        self.e.positions["jay"] = (12, 14)
        self.e.profiles["jay"]["vision_radius"] = 5
        visible = self.e.visible("jay")
        self.assertTrue({(7, 14), (17, 14), (12, 19), (15, 18)} <= visible)
        self.assertNotIn((16, 18), visible)
        self.assertIn((12, 9), visible)  # Opaque file cabinet is itself visible.
        self.assertIn((10, 11), self.e.visible("jay"))  # Beyond a low desk.
        # Paint the same walk-blocking tile first as a low desk, then a tall shelf.
        cell = 14*self.e.map.width + 13
        self.e.map.layers["Collision"][cell] = self.e.map.graphics["collision"]
        for prop, transmits in [("desk", True), ("books", False)]:
            self.e.map.layers["Furniture"][cell] = self.e.map.graphics[prop]
            view = self.e.observe("jay")
            self.assertIn((13, 14), view["tiles"])
            self.assertNotIn((13, 14), view["walkable"])
            self.assertEqual((14, 14) in view["tiles"], transmits)
            self.assertEqual((13, 15) in view["tiles"], transmits)
            self.assertNotIn(prop, [o["kind"] for o in view["objects"]])

    def test_locked_closed_and_open_door_filter_the_same_observation(self):
        self.e.positions.update(jay=(30, 4), mark=(30, 2))
        self.assertNotIn((30, 2), self.e.visible("jay"))
        self.e.unlock()
        view = self.e.observe("jay")
        self.assertIn((30, 3), view["tiles"])
        self.assertNotIn((30, 3), view["walkable"])
        self.assertNotIn("mark", view["agents"])
        self.assertNotIn("west_passage", json.dumps(asdict(self.e.context("jay"))))
        self.assertTrue(self.e.act("jay", {"action": "interact", "object_id": "left"}).ok)
        view = self.e.observe("jay")
        self.assertEqual(view["agents"], {"mark": (30, 2)})
        self.assertEqual(view["room"], "exit_lobby")
        self.assertIn((30, 3), view["walkable"])
        self.assertEqual(set(view["tiles"]), self.e.visible("jay"))
        self.assertNotIn("west_passage", self.e.memory["jay"].visited_rooms)
        self.assertFalse(any(ev["kind"] == "door" for ev in self.e.recent["stan"]))

    def test_unseen_world_changes_are_indistinguishable_to_jay(self):
        other = Engine()
        other.positions["stan"] = self.e.positions["stan"] = (35, 4)
        other.objects["metal_wings"]["content"] = "PRIVATE OTHER DOCUMENT"
        other.objects["metal_wings"]["name"] = "HIDDEN FIXTURE"
        other.unlock()
        other.act("stan", {"action": "speak", "message": "OFFSITE MESSAGE"})
        original, altered = self.e.context("jay"), other.context("jay")
        self.assertEqual(original, altered)
        payload = json.dumps(asdict(altered))
        for hidden in ("PRIVATE OTHER DOCUMENT", "HIDDEN FIXTURE", "OFFSITE MESSAGE",
                       "counterparts", "west_passage", "Furniture", "atlas", '"color"', '"listeners"'):
            self.assertNotIn(hidden, payload)
        self.assertFalse(any("clue" in o or "content" in o or "description" in o
                             for o in altered.observation["objects"]))

    def test_documents_memories_and_messages_have_separate_lifetimes(self):
        self.e.positions.update(jay=(9, 9), mark=(9, 10))
        action = {"action": "inspect", "object_id": "eden_painting"}
        info = self.e.act("jay", action).observation
        self.e.act("jay", {"action": "speak", "message": "I found a letter."})
        jay, mark = self.e.context("jay"), self.e.context("mark")
        self.assertEqual(jay.knowledge["documents"]["eden_painting"], info["content"])
        self.assertEqual(jay.knowledge["clues"]["eden_painting"], info["clue"])
        self.assertEqual(mark.knowledge["documents"], {})
        self.assertEqual(mark.knowledge["clues"], {})
        self.assertNotIn(info["content"], json.dumps(asdict(mark)))
        self.assertIn("I found a letter.", json.dumps(mark.observation["recent_events"]))
        self.assertFalse(any(entry["kind"] == "read_document" for entry in mark.memories))
        self.e.act("jay", action)
        self.e.reset()
        recall = self.e.context("jay")
        self.assertEqual(recall.memories, jay.memories)
        self.assertEqual(recall.knowledge["documents"], jay.knowledge["documents"])
        self.assertEqual(recall.knowledge["clues"], jay.knowledge["clues"])
        self.assertEqual(recall.observation["recent_events"], [])
        self.assertIsNone(recall.last_result)
        self.assertEqual(len(self.e.conversation), 1)
        restored = Engine(memory_store=self.store)
        self.assertEqual(restored.context("jay").memories, jay.memories)
        self.assertEqual(restored.context("mark").knowledge["documents"], {})

    def test_threshold_remembered_without_revealing_other_rooms(self):
        self.assertEqual(self.e.observe("jay")["known_exits"], {})
        self.e.positions["jay"] = (17, 14)
        context = self.e.context("jay")
        self.assertEqual(context.observation["known_exits"], {"west_threshold": (18, 14)})
        self.assertEqual(context.knowledge["visited_rooms"], ["starting_office"])
        self.assertNotIn("corridor", json.dumps(asdict(context)))
        self.e.reset()
        current = self.e.observe("jay")
        self.assertNotIn((18, 14), current["tiles"])
        self.assertEqual(current["known_exits"], {"west_threshold": (18, 14)})
        self.assertEqual(self.e.observe("mark")["known_exits"], {})

    def test_controller_snapshot_mutation_cannot_change_the_world_or_memory(self):
        self.e.positions["jay"] = (9, 9)
        self.e.act("jay", {"action": "inspect", "object_id": "eden_painting"})
        ctx = self.e.context("jay")
        original = deepcopy(ctx)
        ctx.identity["personality"]["strengths"].clear()
        ctx.observation["agents"].clear()
        ctx.observation["objects"][0]["name"] = "changed"
        ctx.observation["recent_events"][0].clear()
        ctx.knowledge["documents"].clear()
        ctx.knowledge["walkable"].clear()
        ctx.memories[0].clear()
        ctx.last_result["observation"].clear()
        self.assertEqual(self.e.context("jay"), original)


class HearingTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine()
        self.e.positions.update(jay=(30, 4), mark=(30, 2), stan=(35, 4))

    def speak(self, text):
        return self.e.act("jay", {"action": "speak", "message": text})

    def messages(self, actor):
        return [ev for ev in self.e.observe(actor)["recent_events"] if ev["kind"] == "speech"]

    def test_door_range_boundary_and_no_receipt_or_knowledge_leak(self):
        self.e.config["hearing_radius"] = 5
        self.speak("locked")
        self.e.unlock()
        self.speak("closed")
        self.assertEqual(self.messages("mark"), [])
        self.assertEqual([ev["message"] for ev in self.messages("stan")], ["locked", "closed"])
        self.e.positions["stan"] = (36, 4)
        self.e.act("jay", {"action": "interact", "object_id": "left"})
        self.assertEqual(self.speak("open").observation, {"message": "open"})
        heard, = self.messages("mark")
        self.assertEqual((heard["speaker"], heard["message"]), ("jay", "open"))
        self.assertNotIn("listeners", heard)
        self.assertNotIn("position", heard)
        self.assertEqual(len(self.messages("stan")), 2)
        self.assertEqual([event["listeners"] for event in self.e.conversation], [["stan"], ["stan"], ["mark"]])
        self.assertFalse(self.e.context("mark").knowledge["documents"])

    def test_partition_and_listener_radius(self):
        self.e.positions.update(jay=(17, 11), mark=(21, 11), stan=(15, 11))
        self.e.profiles["stan"]["hearing_radius"] = 1
        self.speak("first")
        self.assertEqual(self.e.conversation[-1]["listeners"], [])
        self.e.profiles["stan"]["hearing_radius"] = 2
        self.speak("second")
        self.assertEqual(self.e.conversation[-1]["listeners"], ["stan"])
        self.assertFalse(self.messages("mark"))

    def test_full_conversation_outlives_recent_history_and_reset(self):
        for n in range(30):
            self.speak(f"message {n}")
        self.assertEqual(len(self.e.conversation), 30)
        self.assertEqual(len(self.messages("stan")), 24)
        self.e.reset()
        self.assertEqual(self.messages("stan"), [])
        self.assertEqual(self.e.conversation[0]["message"], "message 0")
