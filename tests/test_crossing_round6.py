"""Round 6 regression tests: Overseer, participation modes, and cooperative mechanisms."""

import asyncio
import unittest

from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.level import COMMON_GROUND, FIRST_STEPS, Level
from liminal_loop.crossing.observation import build_observation


class Round6ParticipationTests(unittest.TestCase):
    def test_spectator_solo_cooperative_initialization_and_identities(self):
        spec = Engine(level="first_steps", participation="spectator")
        self.assertEqual(spec.agent_ids, ["jay", "mark", "stan"])
        self.assertIsNone(spec.human_participant)

        solo = Engine(level="first_steps", participation="solo")
        self.assertEqual(solo.agent_ids, ["overseer"])
        self.assertEqual(solo.human_participant, "overseer")

        coop = Engine(level="first_steps", participation="cooperative")
        self.assertEqual(coop.agent_ids, ["overseer", "jay", "mark", "stan"])
        self.assertEqual(coop.human_participant, "overseer")

    def test_unsupported_participation_mode_raises(self):
        with self.assertRaises(ValueError):
            Engine(level="first_steps", participation="invalid_mode")

    def test_overseer_spawn_validation(self):
        no_overseer_lvl = Level(
            id="no_ov", name="No Ov", description="x",
            world_width=960.0, world_height=540.0,
            solids=[(0.0, 480.0, 960.0, 60.0)], platforms=[],
            start_terrain=[(0.0, 480.0, 960.0, 60.0)],
            destination_terrain=[(800.0, 480.0, 160.0, 60.0)],
            spawns={"jay": (32.0, 448.0), "mark": (64.0, 448.0), "stan": (96.0, 448.0)},
            overseer_spawn=None,
            exit_region=(820.0, 448.0, 64.0, 32.0),
            fall_boundary=620.0, pit_bounds=(0.0, 960.0),
        )
        from liminal_loop.crossing.level import LEVEL_REGISTRY
        LEVEL_REGISTRY["no_ov"] = no_overseer_lvl
        try:
            with self.assertRaises(ValueError):
                Engine(level="no_ov", participation="solo")
        finally:
            LEVEL_REGISTRY.pop("no_ov", None)

    def test_cooperative_campaign_level_inclusion(self):
        coop = Engine(level="first_steps", participation="cooperative", progression=True)
        self.assertIn("common_ground", coop.campaign_levels)

        solo = Engine(level="first_steps", participation="solo", progression=True)
        self.assertNotIn("common_ground", solo.campaign_levels)

    def test_universal_movement_and_physics_for_overseer(self):
        engine = Engine(level="first_steps", participation="solo")
        start_x = engine.agents["overseer"].x
        engine.set_input("overseer", right=True)
        engine.step_many(10)
        self.assertGreater(engine.agents["overseer"].x, start_x)
        engine.clear_input("overseer")
        start_y = engine.agents["overseer"].y
        engine.jump("overseer")
        engine.step_many(3)
        self.assertLess(engine.agents["overseer"].y, start_y)

    def test_solo_movement_without_autonomous_provider_requests(self):
        engine = Engine(level="first_steps", participation="solo")
        self.assertEqual([aid for aid in engine.agent_ids if aid != "overseer"], [])
        self.assertIsNone(engine.scheduler.pending)
        engine.step_many(5)
        self.assertEqual(engine.status().get("llm_stats", {}).get("requests", 0), 0)

    def test_human_turn_submission_validation_and_waiting(self):
        engine = Engine(level="first_steps", participation="cooperative")
        engine.scheduler.start()
        # First turn in cooperative mode is overseer; update(0.1) must not advance autonomous agents.
        engine.scheduler.update(0.1)
        self.assertTrue(engine.scheduler.waiting_for_human)
        self.assertEqual(engine.scheduler.human_turn_agent, "overseer")
        self.assertEqual(engine.scheduler.decision_count, 0)

        start_x = engine.agents["overseer"].x
        # Invalid action is rejected without moving overseer.
        bad_res = engine.submit_human_action({"action": "teleport", "direction": "right", "distance": 999})
        self.assertEqual(bad_res[0], "rejected")
        self.assertEqual(engine.agents["overseer"].x, start_x)

        # Valid action is accepted and executes on a fresh turn.
        engine2 = Engine(level="first_steps", participation="cooperative")
        engine2.scheduler.start()
        engine2.scheduler.update(0.1)
        ok = engine2.submit_human_action({"action": "walk", "direction": "right", "distance": 64})
        self.assertTrue(ok)
        for _ in range(30):
            engine2.scheduler.update(1.0 / 60.0)
        self.assertGreater(engine2.scheduler.decision_count, 0)

    def test_cooperative_scheduling_order_and_skipping_exited(self):
        engine = Engine(level="first_steps", participation="cooperative")
        engine.scheduler.start()
        self.assertEqual(engine.scheduler.order, ["overseer", "jay", "mark", "stan"])
        # Mark jay as exited; order should skip jay.
        engine.agents["jay"].exited = True
        engine.scheduler.update(1.0 / 60.0)
        self.assertTrue(engine.scheduler.waiting_for_human)
        ok = engine.submit_human_action({"action": "idle", "duration": 0.1})[0]
        self.assertTrue(ok)
        for _ in range(25):
            engine.scheduler.update(1.0 / 60.0)
        # Next turn should not be jay.
        self.assertNotEqual(engine.scheduler.active_agent, "jay")

    def test_human_aware_observations(self):
        engine = Engine(level="common_ground", participation="cooperative")
        obs = build_observation(engine, "jay")
        self.assertEqual(obs["participation_mode"], "cooperative")
        self.assertTrue(obs["human_controlled_overseer"])
        self.assertIsNotNone(obs["overseer"])
        self.assertIn("mechanisms", obs)
        self.assertIn("pressure_plates", obs["mechanisms"])
        self.assertIn("doors", obs["mechanisms"])
        self.assertIn("release_mechanisms", obs["mechanisms"])

    def test_shared_resets_triggered_by_overseer_and_autonomous_agent(self):
        engine = Engine(level="first_steps", participation="cooperative")
        attempt_0 = engine.attempt
        engine.trigger_shared_reset("overseer")
        self.assertEqual(engine.attempt, attempt_0 + 1)
        engine.trigger_shared_reset("jay")
        self.assertGreaterEqual(engine.attempt, attempt_0 + 1)

    def test_stale_async_response_rejected_on_reset_and_level_change(self):
        engine = Engine(level="first_steps", participation="spectator")

        class SlowController:
            async def decide(self, observation):
                await asyncio.sleep(0.05)
                return {"action": "walk", "direction": "right", "distance": 64}

        engine.scheduler.set_controller("jay", SlowController())
        engine.scheduler.start()
        engine.scheduler.update(1.0 / 60.0)
        engine.restart_attempt()
        self.assertIsNone(engine.scheduler.pending)

        engine.scheduler.update(1.0 / 60.0)
        engine.change_level("the_ascent")
        self.assertIsNone(engine.scheduler.pending)


class Round6MechanismTests(unittest.TestCase):
    def test_pressure_plate_door_collision_and_release_latching(self):
        engine = Engine(level="common_ground", participation="cooperative")
        door_rect = COMMON_GROUND.doors[0]["rect"]
        plate_rect = COMMON_GROUND.pressure_plates[0]["rect"]
        rel_rect = COMMON_GROUND.release_mechanisms[0]["rect"]

        # Door starts closed and is in solids.
        self.assertEqual(engine.mechanism_state["doors"]["common_ground_door"], "closed")
        self.assertIn(list(door_rect), engine._solids())

        # Closed door blocks movement and cannot be jumped over.
        jay = engine.agents["jay"]
        jay.x = door_rect[0] - jay.width - 2.0
        jay.y = 480.0 - jay.height
        engine.set_input("jay", right=True)
        engine.jump("jay")
        engine.step_many(60)
        self.assertLessEqual(jay.x + jay.width, door_rect[0] + 1.0)
        engine.clear_input("jay")

        # Stepping on pressure plate opens door.
        mark = engine.agents["mark"]
        mark.x = plate_rect[0] + 4.0
        mark.y = 480.0 - mark.height
        engine.step_many(2)
        self.assertTrue(engine.mechanism_state["pressure_plates"]["common_ground_plate"])
        self.assertEqual(engine.mechanism_state["doors"]["common_ground_door"], "open")
        self.assertNotIn(list(door_rect), engine._solids())

        # Jay can traverse open door.
        jay.x = door_rect[0] - jay.width - 2.0
        jay.y = 480.0 - jay.height
        engine.set_input("jay", right=True)
        engine.step_many(30)
        self.assertGreater(jay.x, door_rect[0] + door_rect[2])
        engine.clear_input("jay")

        # Stepping off plate closes door, unless someone is inside doorway (no trapping).
        jay.x = door_rect[0] + 2.0
        jay.y = 480.0 - jay.height
        mark.x = 32.0
        engine.step_many(2)
        self.assertEqual(engine.mechanism_state["doors"]["common_ground_door"], "open")

        # Once jay clears doorway, door closes.
        jay.x = door_rect[0] + door_rect[2] + 10.0
        engine.step_many(2)
        self.assertEqual(engine.mechanism_state["doors"]["common_ground_door"], "closed")

        # Stepping on release latches door open even without plate occupant.
        jay.x = rel_rect[0] + 4.0
        jay.y = 480.0 - jay.height
        engine.step_many(2)
        self.assertTrue(engine.mechanism_state["releases"]["common_ground_release"])
        self.assertEqual(engine.mechanism_state["doors"]["common_ground_door"], "open")

        # Mechanism state resets between attempts.
        engine.restart_attempt()
        self.assertFalse(engine.mechanism_state["pressure_plates"]["common_ground_plate"])
        self.assertFalse(engine.mechanism_state["releases"]["common_ground_release"])
        self.assertEqual(engine.mechanism_state["doors"]["common_ground_door"], "closed")

    def test_scripted_human_agent_common_ground_completion(self):
        engine = Engine(level="common_ground", participation="cooperative")
        engine.scheduler.start()
        max_steps = 400
        for _ in range(max_steps):
            if engine.complete:
                break
            if engine.scheduler.waiting_for_human and not engine.agents["overseer"].exited:
                ob = engine.agents["overseer"]
                door_open = engine.mechanism_state["doors"]["common_ground_door"] == "open"
                rel_active = engine.mechanism_state["releases"]["common_ground_release"]
                plate_x = 200.0
                if not door_open and not rel_active and ob.x < plate_x:
                    engine.submit_human_action({"action": "walk", "direction": "right", "distance": min(128.0, plate_x - ob.x + 8.0)})
                elif not door_open and not rel_active:
                    engine.submit_human_action({"action": "idle", "duration": 0.4})
                else:
                    engine.submit_human_action({"action": "walk", "direction": "right", "distance": 128.0})
            engine.scheduler.step_decision()
        self.assertTrue(engine.complete, f"Common Ground not completed; exited={ {k: v.exited for k, v in engine.agents.items()} }")
        self.assertTrue(all(b.exited for b in engine.agents.values()))


if __name__ == "__main__":
    unittest.main()
