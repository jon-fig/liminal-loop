"""All Groq requests terminate in memory, including timeout and cancellation tests."""
import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from dataclasses import asdict
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import httpx

from liminal_loop.llm.actions import ACTION_SCHEMA, parse_action
from liminal_loop.llm.controller import RequestGate, groq_controllers, messages_for
from liminal_loop.llm.provider import DecisionError, GroqProvider, retry_seconds
from liminal_loop.llm.settings import Settings
from liminal_loop.main import main
from liminal_loop.simulation.engine import Engine


TEST_KEY = "mock-credential-for-unit-tests"
WAIT = {"action": "move", "target": "starting_office"}


def response(action=WAIT, usage=None, finish="stop"):
    return httpx.Response(200, json={
        "choices": [{"finish_reason": finish, "message": {"content": json.dumps(action), "reasoning": "private reasoning"}}],
        "usage": usage if usage is not None else {"prompt_tokens": 13, "completion_tokens": 7, "total_tokens": 20},
    })


class RecordingGate(RequestGate):
    """Logical time for tests that exercise multi-second Retry-After deadlines."""
    def __init__(self):
        super().__init__(0)
        self.delays = []
        self.deadline = 0

    def defer(self, seconds):
        self.deadline = max(self.deadline, seconds)

    async def wait(self):
        self.delays.append(self.deadline)
        self.deadline = 0


class ConfigurationTests(unittest.TestCase):
    def test_live_cli_wires_all_three_profiles_to_the_configured_provider(self):
        def configure(settings, agents):
            provider = GroqProvider(settings, httpx.MockTransport(lambda req: response()))
            return groq_controllers(settings, agents, provider)
        env = dict(LLM_PROVIDER="groq", CONTROLLER_MODE="llm", LLM_RESPONSE_FORMAT="json_object", ACTIVE_AGENTS="jay,mark,stan", GROQ_API_KEY=TEST_KEY, LLM_MIN_REQUEST_INTERVAL="0")
        output = StringIO()
        with (patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", ["liminal-loop", "--headless", "3"]),
              patch("liminal_loop.llm.controller.groq_controllers", side_effect=configure), redirect_stdout(output)):
            main()
        report = json.loads(output.getvalue())
        self.assertEqual((report["tick"], report["llm"]["requests"]), (3, 3))
        self.assertEqual(set(report["agents"]), {"jay", "mark", "stan"})
        self.assertTrue(all(d["provider"] == "groq" and d["requests"] == 1 for d in report["agents"].values()))
        self.assertNotIn(TEST_KEY, output.getvalue())

    def test_example_is_offline_and_process_environment_overrides_dotenv(self):
        example = Path(__file__).resolve().parents[1]/".env.example"
        self.assertEqual(Settings.load(example, {}).mode, "deterministic")
        with self.assertRaisesRegex(ValueError, "GROQ_API_KEY"):
            Settings.load(example, {"CONTROLLER_MODE": "llm"})
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp)/".env"
            local.write_text(f"CONTROLLER_MODE=llm\nGROQ_API_KEY={TEST_KEY}\nLLM_MAX_RETRIES=1\n")
            settings = Settings.load(local, {"LLM_MAX_RETRIES": "3", "LLM_TEMPERATURE": "0"})
        self.assertEqual((settings.mode, settings.max_retries, settings.temperature), ("llm", 3, 0))
        self.assertEqual(settings.model, "openai/gpt-oss-120b")
        self.assertNotIn(TEST_KEY, repr(settings))
        for name, bad in [("CONTROLLER_MODE", "auto"), ("LLM_PROVIDER", "other"), ("LLM_TEMPERATURE", "nan"),
                          ("LLM_MIN_REQUEST_INTERVAL", "-1"), ("LLM_MAX_RETRIES", "11"),
                          ("LLM_REQUEST_TIMEOUT", "0"), ("LLM_MAX_OUTPUT_TOKENS", "many"),
                          ("LLM_BASE_URL", "https://user:secret@example.com"), ("LLM_MODEL", "")]:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                Settings.load(example, {"CONTROLLER_MODE": "llm", "GROQ_API_KEY": TEST_KEY, name: bad})

    def test_only_five_strict_action_shapes_and_safe_diagnostics(self):
        for action in [WAIT, {"action": "speak", "target": "mark", "text": "Here"},
                       {"action": "investigate", "target": "page"},
                       {"action": "investigate", "target": "console", "input": {"slot": 13, "letter": "V"}},
                       {"action": "investigate", "target": "console", "input": {"word": "guess"}},
                       {"action": "speak", "target": "overseer", "text": "Can you hear me?"}]:
            self.assertEqual(parse_action(json.dumps(action), TEST_KEY), action)
        for raw in ["", "one moment", "[]", '{"action":"wait","action":"wait"}',
                    '{"action":"move_to","target":[true,2]}', '{"action":"move_to","target":[1.0,2]}',
                    '{"action":"wait","unlock":true}', '{"action":"reset"}', '{"action":"run_shell"}',
                    '{"action":"inspect","object_id":"x","input":{}}', '{"action":"speak","message":"  "}',
                    json.dumps({"action": "speak", "message": "x"*401}),
                    json.dumps({"action": "speak", "message": "\x00"}),
                    json.dumps({"action": "speak", "message": f"Authorization: Bearer {TEST_KEY}"})]:
            with self.subTest(raw=raw[:16]), self.assertRaises(DecisionError) as error:
                parse_action(raw, TEST_KEY)
            self.assertNotIn(TEST_KEY, str(error.exception))

    def test_prompts_are_private_and_bounded_through_resets(self):
        e = Engine()
        e.positions.update(jay=(32, 4), mark=(9, 9), stan=(8, 9))
        e.act("jay", dict(action="interact", object_id="hangman_terminal", input=dict(slot=3, letter="V")))
        e.act("jay", dict(action="speak", message="unheard in the office"))
        e.act("stan", dict(action="inspect", object_id="eden_painting"))
        for i in range(35):
            e.act("stan", dict(action="speak", message=f"I heard the clock {i}."))
        e.reset()
        mark = messages_for(e.context("mark"))
        payload = json.dumps(mark)
        details = json.loads(mark[1]["content"])
        self.assertEqual(len(details["heard"]), 8)
        self.assertEqual(details["heard"][-1]["speaker"], "stan")
        self.assertFalse(details["readings"] or details["placement_memory"])
        for hidden in ("unheard in the office", "hangman_terminal", "left_exit",
                       "I heard the clock 0.", "I heard the clock 26.", "Garden of Eden",
                       "IN-A-GADDA-DA-VIDA", "INAGADDADAVIDA", "listeners", "atlas", "placed_by", TEST_KEY,
                       e.profiles["jay"]["personality"]["summary"]):
            self.assertNotIn(hidden, payload)
        self.assertIn(e.profiles["mark"]["personality"]["summary"], mark[0]["content"])
        for agent in e.profiles:
            for snapshot in (asdict(e.context(agent)), messages_for(e.context(agent)), ACTION_SCHEMA):
                self.assertNotIn("IN-A-GADDA-DA-VIDA", json.dumps(snapshot).upper())
        self.assertLess(len(payload), 7000)


class GroqTests(unittest.TestCase):
    def world(self, handler, **changes):
        opts = dict(mode="llm", api_key=TEST_KEY, min_interval=0, max_retries=0)
        opts.update(changes)
        settings = Settings(**opts)
        e = Engine()
        provider = GroqProvider(settings, httpx.MockTransport(handler))
        e.controllers.update(groq_controllers(settings, e.profiles, provider))
        self.addCleanup(e.scheduler.close)
        return e

    def test_real_request_shape_sequential_contexts_and_token_accounting(self):
        requests = []
        actions = [WAIT, dict(action="speak", target="stan", text="Still here."), WAIT]
        def handler(req):
            self.assertEqual(str(req.url), "https://api.groq.com/openai/v1/chat/completions")
            self.assertEqual(req.headers["authorization"], "Bearer " + TEST_KEY)
            body = json.loads(req.content)
            self.assertEqual(set(body), {"model", "messages", "max_completion_tokens", "temperature", "response_format", "tool_choice"})
            self.assertEqual(body["model"], "openai/gpt-oss-120b")
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertEqual(body["tool_choice"], "none")
            self.assertNotIn(TEST_KEY, str(body))
            requests.append(json.loads(body["messages"][1]["content"]))
            return response(actions[len(requests)-1])
        e = self.world(handler)
        self.assertEqual(list(e.advance()), ["jay", "mark", "stan"])
        self.assertEqual(e.tick, 3)
        self.assertIn("jay", requests[1]["visible_people"])
        self.assertEqual(requests[2]["heard"][-1]["message"], "Still here.")
        self.assertEqual(len(requests), 3)
        summary = e.summary()
        self.assertEqual(summary["llm"], dict(requests=3, usage_reports=3, input_tokens=39, output_tokens=21,
                                               total_tokens=60, provider_errors=0))
        for agent, action in zip(e.profiles, actions):
            self.assertEqual(summary["agents"][agent]["requests"], 1)
            self.assertEqual(summary["agents"][agent]["last_action"], action)
        self.assertNotIn("private reasoning", str(summary))

    def test_rate_limit_respects_retry_after_and_accounts_only_returned_usage(self):
        responses = [httpx.Response(429, headers={"Retry-After": "5"}, json={"error": {"message": TEST_KEY}}),
                     response(usage={"prompt_tokens": 6, "completion_tokens": 2, "total_tokens": 11})]
        e = self.world(lambda req: responses.pop(0), max_retries=1)
        gate = e.controllers["jay"].gate = RecordingGate()
        _, result = e.scheduler.step_decision()
        self.assertTrue(result.ok)
        self.assertEqual(gate.delays, [0, 5])
        self.assertEqual(e.tick, 1)
        usage = e.summary()["llm"]
        self.assertEqual(usage, dict(requests=2, usage_reports=1, input_tokens=6, output_tokens=2,
                                     total_tokens=11, provider_errors=1))
        self.assertNotIn(TEST_KEY, json.dumps(e.summary()))
        self.assertEqual(retry_seconds("invalid"), 0)
        self.assertGreater(retry_seconds("Tue, 15 Dec 2099 10:00:00 GMT"), 0)

    def test_exhausted_timeouts_preserve_turn_and_manual_retry(self):
        calls = []
        def handler(req):
            calls.append(1)
            if len(calls) <= 3:
                raise httpx.ReadTimeout(TEST_KEY)
            return response()
        e = self.world(handler, max_retries=2)
        e.controllers["jay"].gate = RecordingGate()
        e.scheduler.resume()
        actor, result = e.scheduler.step_decision()
        self.assertEqual((actor, result.ok, e.scheduler.next_agent, e.tick), ("jay", False, "jay", 0))
        self.assertEqual(len(calls), 3)
        self.assertIn("timed out", e.scheduler.error)
        self.assertFalse(e.scheduler.running or e.attempts)
        self.assertNotIn(TEST_KEY, str(e.events)+str(e.summary())+str(result))
        e.scheduler.resume()
        self.assertTrue(e.scheduler.step_decision()[1].ok)
        self.assertEqual((e.tick, e.scheduler.next_agent), (1, "mark"))
        self.assertEqual(e.summary()["llm"]["provider_errors"], 3)

    def test_bad_json_action_and_incomplete_response_spend_tokens_but_no_turn(self):
        bad_json = httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{"}}],
                                             "usage": {"total_tokens": 3}})
        legal_but_remote = {"action": "investigate", "target": "hangman_terminal", "input": {"slot": 0, "letter": "I"}}
        replies = [bad_json, response(dict(action="unlock")), response(finish="length"),
                   response({"action": "speak", "message": "Bearer " + TEST_KEY}), response(legal_but_remote)]
        e = self.world(lambda req: replies.pop(0))
        for _ in range(4):
            self.assertFalse(e.scheduler.step_decision()[1].ok)
            self.assertEqual((e.tick, e.scheduler.next_agent), (0, "jay"))
            self.assertFalse(e.attempts)
        d = e.scheduler.diagnostics("jay")
        self.assertEqual((d["invalid_responses"], d["requests"], d["total_tokens"]), (4, 4, 63))
        self.assertNotIn(TEST_KEY, json.dumps(d))
        self.assertEqual([r["category"] for r in d["history"]][:3], ["malformed_json", "invalid_action", "output_length"])
        self.assertEqual(d["history"][2]["finish_reason"], "length")
        # A structurally valid action still goes through engine reach and sight checks.
        self.assertFalse(e.scheduler.step_decision()[1].ok)
        self.assertEqual((e.tick, e.scheduler.next_agent), (1, "mark"))
        self.assertFalse(e.attempts or e.scheduler.error)

    def test_unavailable_model_is_identified_without_echoing_headers_or_changing_model(self):
        calls = []
        def handler(req):
            calls.append(json.loads(req.content)["model"])
            return httpx.Response(404, json={"error": {"message": "Authorization: Bearer "+TEST_KEY}})
        e = self.world(handler, model="example/unavailable", max_retries=2)
        result = e.scheduler.step_decision()[1]
        self.assertIn("example/unavailable", result.message)
        self.assertIn("unavailable", result.message)
        self.assertEqual(calls, ["example/unavailable"])
        self.assertEqual(e.tick, 0)
        for secret in (TEST_KEY, "Authorization", "Bearer"):
            self.assertNotIn(secret, str(e.events)+str(e.summary())+str(result))

    def test_invalid_proposal_retries_then_places_once_for_the_same_agent(self):
        requests = []
        def handler(req):
            requests.append(json.loads(req.content)["messages"])
            if len(requests) == 1:
                return response(dict(action="unlock"))
            return response(dict(action="investigate", target="hangman_terminal", input=dict(slot=0, letter="I")))
        e = self.world(handler, max_retries=1)
        e.controllers["jay"].gate = RecordingGate()
        e.positions["jay"] = (32, 4)
        result = e.scheduler.step_decision()[1]
        self.assertTrue(result.ok)
        self.assertEqual(result.observation["outcome"], "correct")
        self.assertEqual((e.tick, len(e.attempts), e.scheduler.next_agent), (1, 1, "mark"))
        self.assertEqual(e.attempts[-1]["actor"], "jay")
        self.assertFalse(e.memory["mark"].placements)
        self.assertEqual(requests[0], requests[1][:2])
        self.assertEqual(e.summary()["llm"]["requests"], 2)

    def test_render_clock_cancels_one_live_request_and_discards_late_response(self):
        active = peak = calls = 0
        async def handler(req):
            nonlocal active, peak, calls
            active += 1
            calls += 1
            peak = max(active, peak)
            try:
                if calls == 1:
                    try:
                        await asyncio.sleep(60)
                    except asyncio.CancelledError:
                        return response(dict(action="speak", message="Stale"))
                return response()
            finally:
                active -= 1
        e = self.world(handler)
        scheduler = e.scheduler
        scheduler.request_step()
        for _ in range(12):
            scheduler.update(1)
        self.assertEqual((e.tick, active, calls), (0, 1, 1))
        scheduler.pause()
        e.reset()
        self.assertTrue(scheduler.step_decision()[1].ok)
        self.assertEqual((peak, active, calls, e.tick, e.cycle), (1, 0, 2, 1, 2))
        self.assertFalse(e.conversation)
        self.assertEqual(scheduler.next_agent, "mark")

    def test_deadline_and_transient_server_failure_have_bounded_retries(self):
        calls = []
        async def handler(req):
            calls.append(1)
            if len(calls) == 1:
                await asyncio.sleep(10)
            if len(calls) == 2:
                return httpx.Response(503)
            return response(usage={})
        e = self.world(handler, timeout=.025, max_retries=2)
        e.controllers["jay"].gate = RecordingGate()
        self.assertTrue(e.scheduler.step_decision()[1].ok)
        d = e.scheduler.diagnostics("jay")
        self.assertEqual((d["requests"], d["provider_errors"], d["usage_reports"], e.tick), (3, 2, 0, 1))

    def test_request_spacing_is_shared_across_agents(self):
        starts = []
        def handler(req):
            starts.append(time.monotonic())
            return response()
        e = self.world(handler, min_interval=.04)
        e.advance()
        self.assertEqual(len(starts), 3)
        self.assertTrue(all(b-a >= .035 for a, b in zip(starts, starts[1:])))
