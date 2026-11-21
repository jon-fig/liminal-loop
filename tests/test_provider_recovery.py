"""Milestone B: quota windows, structured-output recovery and tracing."""
import json
from pathlib import Path

import httpx

from liminal_loop.llm.controller import RequestGate, groq_controllers, messages_for
from liminal_loop.llm.provider import GroqProvider
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Engine

KEY = "mock-credential-for-unit-tests"
DAILY = {"error": {"message": "Rate limit reached for model `openai/gpt-oss-120b` on tokens per day (TPD): "
                              "Limit 200000, Used 198785, Requested 1678. Please try again in 3m20.016s.",
                   "type": "tokens", "code": "rate_limit_exceeded"}}
MINUTE = {"error": {"message": "Rate limit reached ... on tokens per minute (TPM): "
                               "Limit 8000, Used 7900, Requested 500.",
                    "type": "tokens", "code": "rate_limit_exceeded"}}


class Gate(RequestGate):
    def __init__(self):
        super().__init__(0)
        self.delays = []

    def defer(self, seconds):
        self.delays.append(seconds)

    async def wait(self):
        pass


def reply(action):
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
                                                  "message": {"content": json.dumps(action)}}],
                                     "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})


def world(handler, **changes):
    opts = dict(mode="llm", api_key=KEY, min_interval=0, max_retries=2)
    opts.update(changes)
    settings = Settings(**opts)
    engine = Engine(active_agents=["jay"])
    engine.controllers.update(groq_controllers(settings, engine.roster,
                                               GroqProvider(settings, httpx.MockTransport(handler))))
    engine.controllers["jay"].gate = Gate()
    return engine, engine.controllers["jay"].gate


def test_exhausted_daily_quota_is_not_retried_or_slept():
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "201", "x-ratelimit-remaining-tokens": "8000"},
                              json=DAILY)
    engine, gate = world(handler)
    try:
        result = engine.scheduler.step_decision()[1]
        assert not result.ok and len(calls) == 1 and gate.delays == []
        history = engine.scheduler.diagnostics("jay")["history"][-1]
        assert history["category"] == "quota_exhausted" and history["session_fatal"]
        assert history["limits"]["window"] == "day" and history["limits"]["used"] == 198785
        assert "daily quota exhausted" in engine.scheduler.error
        assert "198785" in engine.scheduler.error and KEY not in engine.scheduler.error
        assert engine.scheduler.next_agent == "jay"
    finally:
        engine.scheduler.close()


def test_temporary_minute_limit_still_retries_after_its_window():
    responses = [httpx.Response(429, headers={"retry-after": "4"}, json=MINUTE), reply({"action": "move", "target": "starting_office"})]
    engine, gate = world(lambda request: responses.pop(0), max_retries=1)
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert not responses and gate.delays == [4, 4]
        history = engine.scheduler.diagnostics("jay")["history"]
        assert history[0]["category"] == "rate_limit" and history[0]["limits"]["window"] == "minute"
        assert history[1]["status"] == "success"
    finally:
        engine.scheduler.close()


def test_output_parse_failed_gets_one_corrective_retry():
    requests = []
    def handler(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(400, json={"error": {"code": "output_parse_failed", "type": "invalid_request_error",
                                                       "failed_generation": "A D G I N V " * 400}})
        return reply({"action": "move", "target": "starting_office"})
    engine, gate = world(handler, max_retries=0)
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert len(requests) == 2
        assert [m["role"] for m in requests[1]["messages"]] == ["system", "user", "user"]
        assert "Do not describe your reasoning." in requests[1]["messages"][2]["content"]
        history = engine.scheduler.diagnostics("jay")["history"]
        assert history[0]["category"] == "output_parse_failed" and history[0]["repair"]
        assert history[0]["retryable"] and history[1]["status"] == "success"
    finally:
        engine.scheduler.close()


def test_repeated_parse_failures_stop_after_the_single_repair():
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"error": {"code": "output_parse_failed",
                                                   "failed_generation": "endless reasoning"}})
    engine, _ = world(handler, max_retries=0)
    try:
        result = engine.scheduler.step_decision()[1]
        assert not result.ok and len(calls) == 2
        assert "HTTP 400" in engine.scheduler.error
        assert engine.scheduler.next_agent == "jay" and engine.tick == 0
        assert engine.scheduler.diagnostics("jay")["provider_errors"] == 2
    finally:
        engine.scheduler.close()


def test_decision_trace_is_opt_in_and_credential_free(tmp_path):
    path = tmp_path / "trace" / "decisions.jsonl"
    engine, _ = world(lambda request: reply({"action": "move", "target": "starting_office"}), trace_path=str(path))
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert path.is_file()
        line = json.loads(path.read_text().splitlines()[0])
        assert line["agent"] == "jay" and line["requested_action"] == "move"
        assert line["status"] == "success" and line["prompt_characters"] > 0
        assert line["latency"] >= 0 and line["goal"] is None
        assert KEY not in path.read_text()
    finally:
        engine.scheduler.close()
    plain, _ = world(lambda request: reply({"action": "move", "target": "starting_office"}))
    try:
        plain.scheduler.step_decision()
        assert not list(Path(tmp_path).glob("*.jsonl"))
    finally:
        plain.scheduler.close()


def test_prompt_compacts_tiles_and_keeps_terminal_rules_once():
    engine = Engine(active_agents=["jay"])
    engine.positions["jay"] = (32, 4)
    payload = messages_for(engine.context("jay"))[1]["content"]
    view = json.loads(payload)
    assert "visited" not in view
    assert all("rules" not in fixture and "description" not in fixture for fixture in view["fixtures"])
    assert view["terminal"]["pattern"] and view["terminal"]["letters"]
    assert payload.count("Restore the missing song title") == 1
