import json
import os
from unittest.mock import patch

import httpx

from liminal_loop.llm.controller import groq_controllers
from liminal_loop.llm.provider import GroqProvider
from liminal_loop.llm.settings import Settings
from liminal_loop.rendering.inspector import TABS, sections
from liminal_loop.simulation.engine import Engine


def test_mixed_attempts_prompt_privacy_and_display():
    key = "unit-test-secret"
    settings = Settings(mode="llm", api_key=key, min_interval=0, max_retries=0)
    sent = []
    def transport(request):
        sent.append(json.loads(request.content)["messages"])
        if len(sent) == 4:
            return httpx.Response(429, headers={"retry-after":"12", "x-ratelimit-remaining-tokens":"0",
                                                "x-ratelimit-limit-requests":key})
        usage = {"prompt_tokens":12, "completion_tokens":8, "total_tokens":20,
                 "prompt_tokens_details":{"cached_tokens":7}, "completion_tokens_details":{"reasoning_tokens":5}}
        msg = '{"action":"wait"}' if len(sent) <= 2 else "{}"
        return httpx.Response(200, json={"usage":{} if len(sent)==2 else usage,
                                         "choices":[{"finish_reason":"stop","message":{"content":msg}}]})
    e = Engine(active_agents=["stan"])
    e.controllers.update(groq_controllers(settings,e.roster,GroqProvider(settings,httpx.MockTransport(transport))))
    e.act("stan",dict(action="speak",message="Authorization: Bearer "+key))
    try:
        for _ in range(4):
            e.scheduler.step_decision()
        summary = e.summary()
        d = summary["agents"]["stan"]
        assert (d["requests"], d["successful"], d["failed"], d["usage_reports"]) == (4,2,2,2)
        assert (d["average"], d["input_tokens"], d["output_tokens"], d["total_tokens"]) == (20,24,16,40)
        assert (d["cached_tokens"],d["reasoning_tokens"]) == (14,10)
        assert summary["active_count"] == 1 and summary["average_tpm"] > 0
        assert all(e.controllers[a].stats.requests == 0 for a in ("jay","mark"))
        assert d["prompt"] == sent[-1] and key not in json.dumps(sent)
        assert all(r["latency"] >= 0 and r["agent"]=="stan" for r in d["history"])
        last = d["history"][-1]
        assert (last["category"],last["retry_after"],last["status"]) == ("rate_limit",12,"failed")
        assert last["limits"] == {"x-ratelimit-remaining-tokens":0}
        assert last["input_tokens"] is None
        display = str(sections(e,"stan",e.observe("stan"),"LLM"))
        assert "40 total" in display and "rate_limit" in display
        assert key not in display + str(sections(e,"stan",e.observe("stan"),"Prompt"))
    finally:
        e.scheduler.close()


def test_roster_controls_inactive_shortcuts_and_busy_guard():
    import pygame as pg
    from liminal_loop.rendering.viewer import Viewer
    with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
        pg.init()
        try:
            e = Engine(active_agents=["stan"])
            v = Viewer(e)
            v.key(pg.K_1)
            assert v.agent == "stan"
            v.inspector.select_tab(TABS.index("Agents"))
            boxes = dict(v.inspector.roster_buttons(v.panel,e))
            e.scheduler.resume()
            v.click(boxes["jay"].center,1)
            assert v.inspector.selected == {"stan"}
            e.scheduler.pause()
            v.click(boxes["jay"].center,1)
            v.click(boxes["stan"].center,1)
            e.memory["stan"].inspected_slots[0] = "I"
            v.click(boxes[None].center,1)
            assert v.agent == "jay" and tuple(e.positions)==("jay",)
            e.restart_experiment(["stan"])
            assert not e.memory["stan"].inspected_slots
        finally:
            pg.quit()


def test_strict_contract_and_model_controls(tmp_path):
    import asyncio
    import pytest
    from jsonschema import validate
    from liminal_loop.llm.actions import parse_action
    from liminal_loop.llm.provider import ProviderError
    env = dict(CONTROLLER_MODE="llm", GROQ_API_KEY="offline-secret")
    settings = Settings.load(tmp_path / "missing", env)

    def reply(request):
        body = json.loads(request.content)
        assert body["reasoning_effort"] == "low" and body["max_completion_tokens"] == 1024
        fmt = body["response_format"]
        assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"]
        branches = fmt["json_schema"]["schema"]["properties"]["proposal"]["anyOf"]
        tags = [tag for branch in branches for tag in branch["properties"]["action"]["enum"]]
        assert sorted(tags) == ["explore", "inspect", "interact", "move_to", "speak", "wait"]
        for action in [dict(action="wait"), dict(action="explore", region_id="r18-13"),
                       dict(action="move_to", target=[3, 4]),
                       dict(action="inspect", object_id="fixture"), dict(action="interact", object_id="door"),
                       dict(action="speak", message="Hello"), dict(action="interact", object_id="terminal",
                                                                  input=dict(slot=0, letter="V"))]:
            wire_action = dict(action)
            if action["action"] == "interact":
                wire_action.setdefault("input", None)
            wrapped = {"proposal": wire_action}
            validate(wrapped, fmt["json_schema"]["schema"])
            assert parse_action(json.dumps(wrapped), "", wrapped=True) == action
        return httpx.Response(400, headers={"x-request-id": "req_123"},
                              json={"error": {"code": "json_validate_failed", "type": "invalid_request_error",
                                              "failed_generation": '{"message":"offline-secret'}})

    with pytest.raises(ProviderError) as caught:
        asyncio.run(GroqProvider(settings, httpx.MockTransport(reply)).complete([]))
    exc = caught.value
    assert exc.category == "json_validate_failed" and exc.details["request_id"] == "req_123"
    assert exc.details["http_status"] == 400 and "inside a string" in str(exc)
    assert env["GROQ_API_KEY"] not in str(exc)
    for override in [dict(LLM_REASONING_EFFORT="none"), dict(LLM_RESPONSE_FORMAT="invalid"),
                     dict(LLM_MODEL="other", LLM_REASONING_EFFORT="low"),
                     dict(LLM_MODEL="other", LLM_RESPONSE_FORMAT="json_schema")]:
        with pytest.raises(ValueError):
            Settings.load(tmp_path / "missing", env | override)
    other = Settings.load(tmp_path / "missing", env | dict(LLM_MODEL="other"))
    assert (other.reasoning_effort, other.response_format) == ("default", "json_object")


def test_comparison_counts_world_rejections_and_failed_usage():
    import runpy
    from pathlib import Path
    measure = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/compare_decisions.py"))["measure"]
    actions = iter([{"action": "wait"}, {"action": "inspect", "object_id": "unknown"}])
    def reply(req):
        action = next(actions, None)
        if action is None:
            return httpx.Response(400, json={"error": {"code": "json_validate_failed"}, "usage": {"total_tokens": 5}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(action)}}],
                                         "usage": {"total_tokens": 10}})
    e = Engine(active_agents=["jay"])
    s = Settings(min_interval=0, max_retries=0)
    e.controllers.update(groq_controllers(s, e.profiles, GroqProvider(s, httpx.MockTransport(reply))))
    try:
        report = measure(e, 3)
        # The recognized schema failure earns exactly one corrective retry.
        assert (report["requests"], report["accepted_actions"], report["world_rejections"], report["json_failures"]) == (4,1,1,2)
        assert report["reported_tokens_per_accepted"] == 30
    finally:
        e.scheduler.close()


def test_nullable_interaction_input_is_strict_wire_format_only():
    import pytest
    from liminal_loop.llm.actions import parse_action
    from liminal_loop.simulation.controller import DecisionError

    action = dict(action="interact", object_id="hangman_terminal")
    assert parse_action(json.dumps(action), "") == action
    with pytest.raises(DecisionError):
        parse_action(json.dumps(dict(action, input=None)), "")
    with pytest.raises(DecisionError):
        parse_action(json.dumps({"proposal": action}), "", wrapped=True)
    for invalid in [{}, {"slot": -1, "letter": "V"}, {"slot": 0, "letter": "Z"}]:
        with pytest.raises(DecisionError):
            parse_action(json.dumps({"proposal": dict(action, input=invalid)}), "", wrapped=True)
