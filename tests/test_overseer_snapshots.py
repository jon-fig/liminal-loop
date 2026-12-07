"""Deterministic operator behavior and development checkpoint coverage."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from liminal_loop.llm.controller import messages_for
from liminal_loop.simulation.engine import Engine
from liminal_loop.world.grid import neighbors


class OverseerAndSnapshotTests(unittest.TestCase):
    def test_prompt_is_semantic_and_keeps_three_action_contract(self):
        e = Engine()
        prompt = "\n".join(message["content"] for message in messages_for(e.context("jay")))
        for low_level in ('"tiles"', '"walkable"', '"visited_tiles"', '"observed_tiles"', '"new_tiles"'):
            self.assertNotIn(low_level, prompt)
        for action in ('"action":"move"', '"action":"investigate"', '"action":"speak"'):
            self.assertIn(action, prompt)
        self.assertIn("starting_office", prompt)

    def test_overseer_collision_movement_and_speech_without_pause(self):
        e = Engine()
        start = e.overseer_position
        e.scheduler.resume()
        self.assertTrue(e.move_overseer(0, -1))
        self.assertNotEqual(e.overseer_position, start)
        self.assertTrue(e.scheduler.running)
        e.overseer_position = (6, 14)
        self.assertFalse(e.move_overseer(1, 0))  # Jay occupies the destination tile.
        e.overseer_position = (7, 13)
        self.assertEqual(e.observe("jay")["agents"]["overseer"], (7, 13))
        heard = e.overseer_speak("The terminal changed. Compare the clues.")
        self.assertTrue(heard.ok)
        self.assertEqual(set(heard.observation["listeners"]), {"jay", "mark", "stan"})
        self.assertEqual(e.conversation[-1]["speaker"], "overseer")
        self.assertEqual(e.memory["jay"].heard[-1]["message"], "The terminal changed. Compare the clues.")
        self.assertEqual(e.memory["mark"].heard[-1]["speaker"], "overseer")
        self.assertEqual(e.world_activity[-1]["type"], "speech")
        self.assertTrue(e.scheduler.running)

    def test_agent_speech_to_overseer_appears_in_office_conversation(self):
        e = Engine()
        e.overseer_position = e.map.fixtures["hangman_terminal"].pos
        result = e.act("jay", {"action": "speak", "target": "overseer", "text": "The right door is open."})
        self.assertTrue(result.ok, result.message)
        event = e.conversation[-1]
        self.assertEqual(event["speaker"], "jay")
        self.assertEqual(event["target"], "overseer")
        self.assertIn("overseer", event["listeners"])
        self.assertEqual(event["message"], "The right door is open.")

    def test_conversation_teaches_a_report_without_claiming_direct_observation(self):
        e = Engine()
        e.positions.update(jay=(7, 14), mark=(8, 14))
        e.act("jay", {"action": "speak", "message": "I saw slot 0 accept I at the terminal."})
        self.assertIn("slot 0 accept I", e.memory["mark"].heard[-1]["message"])
        self.assertNotIn((0, "I"), e.memory["mark"].placements)
        e.reset()
        self.assertIn("slot 0 accept I", e.memory["mark"].heard[-1]["message"])
        self.assertNotIn((0, "I"), e.memory["mark"].placements)

    def test_agent_yields_hangman_approach_for_teammate(self):
        e = Engine()
        e.positions.update(jay=(32, 4), mark=(31, 3))
        busy = e.act("mark", {"action": "investigate", "target": "hangman_terminal"})
        self.assertEqual(busy.observation["reason"], "target_busy")
        yield_result = e.act("jay", {"action": "move", "target": "away"})
        self.assertTrue(yield_result.ok, yield_result.message)
        terminal = e.map.fixtures["hangman_terminal"].pos
        self.assertNotIn(e.positions["jay"], {terminal, *neighbors(terminal)})
        self.assertTrue(e.act("mark", {"action": "investigate", "target": "hangman_terminal"}).ok)
        self.assertNotIn("hangman_terminal", e.reservations)

    def test_visible_overseer_progress_is_retained_but_unseen_progress_is_not(self):
        e = Engine()
        e.overseer_place(0, "I")  # No agent can see the terminal from the initial room.
        self.assertFalse(any((0, "I") in m.placements for m in e.memory.values()))
        e.reset()
        self.assertFalse(any((0, "I") in m.placements for m in e.memory.values()))
        e.positions["jay"] = (32, 4)
        e.overseer_place(1, "N")
        self.assertTrue(e.memory["jay"].placements[(1, "N")])
        self.assertNotIn((0, "I"), e.memory["jay"].placements)
        self.assertNotIn((1, "N"), e.memory["mark"].placements)
        e.reset()
        self.assertTrue(e.memory["jay"].placements[(1, "N")])
        self.assertNotIn((0, "I"), e.memory["jay"].placements)

    def test_snapshot_round_trip_and_nearly_complete_terminal_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "near-finish.json"
            e = Engine()
            # This checkpoint avoids replaying the setup for an almost complete board.
            for slot, letter in enumerate("INAGADDADAVID"):
                e.overseer_place(slot, letter)
            e.save_snapshot(path)
            saved = e.puzzle.public()["correct"].copy()
            e.overseer_place(13, "A")
            self.assertNotEqual(e.puzzle.public()["correct"], saved)
            e.load_snapshot(path)
            self.assertEqual(e.puzzle.public()["correct"], saved)
            self.assertFalse(e.scheduler.running)
            self.assertEqual(json.loads(path.read_text())["version"], 1)

    def test_snapshot_round_trip_preserves_wrong_word_guesses(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "word-guess.json"
            e = Engine(active_agents=["jay"])
            e.act("jay", {"action": "move", "target": "exit_lobby"})
            e.act("jay", {"action": "investigate", "target": "hangman_terminal",
                          "input": {"word": "wrong title"}})
            e.save_snapshot(path)

            restored = Engine(active_agents=["jay"])
            restored.load_snapshot(path)
            self.assertEqual(restored.puzzle.wrong_words, {"WRONGTITLE"})
            repeated = restored.act("jay", {"action": "investigate", "target": "hangman_terminal",
                                             "input": {"word": "Wrong-Title"}})
            self.assertEqual(repeated.observation["outcome"], "repeat")

    def test_snapshot_restores_last_result_as_dataclass(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            e = Engine()
            e.act("jay", {"action": "wait"})
            e.save_snapshot(path)
            restored = Engine()
            restored.load_snapshot(path)
            # Both the decision context and the inspector serialize last_result
            # with dataclasses.asdict(), which requires the restored dataclass.
            self.assertIsNotNone(restored.context("jay").last_result)
            restored.scheduler.step_decision()

    def test_snapshot_validation_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            e = Engine(); e.save_snapshot(path)
            payload = json.loads(path.read_text()); payload["version"] = 999
            path.write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValueError, "version"):
                e.load_snapshot(path)
            path.write_text("{broken")
            with self.assertRaisesRegex(ValueError, "corrupt"):
                e.load_snapshot(path)

    def test_pending_request_is_cancelled_and_never_restored(self):
        class Pending:
            cancelled = False
            def cancel(self): self.cancelled = True
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            e = Engine(); e.save_snapshot(path)
            pending = Pending(); e.scheduler.pending = pending; e.scheduler.pending_actor = "jay"
            with self.assertRaisesRegex(ValueError, "cancelled"):
                e.load_snapshot(path)
            self.assertTrue(pending.cancelled)
            self.assertFalse(e.scheduler.running)

    @unittest.skipUnless(__import__("importlib.util").util.find_spec("pygame"), "Pygame is required")
    def test_speech_text_focus_does_not_move_agents_or_change_pause(self):
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            import pygame as pg
            from liminal_loop.rendering.viewer import Viewer
            pg.init(); self.addCleanup(pg.quit)
            e = Engine(); e.overseer_position = (7, 13); e.scheduler.resume()
            ui = Viewer(e); before = e.positions.copy()
            ui.key(pg.K_c); ui.text("Useful hint")
            ui.key(pg.K_RETURN)
            self.assertEqual(e.positions, before)
            self.assertTrue(e.scheduler.running)
            self.assertEqual(e.conversation[-1]["message"], "Useful hint")


if __name__ == "__main__":
    unittest.main()
