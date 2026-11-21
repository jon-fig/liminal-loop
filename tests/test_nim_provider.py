"""Milestone C: NVIDIA NIM through the shared OpenAI-compatible transport."""
import json

import httpx
import pytest

from liminal_loop.llm.controller import RequestGate, groq_controllers
from liminal_loop.llm.provider import GroqProvider
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Engine

KEY = "nvapi-mock-credential-for-unit-tests"


class Gate(RequestGate):
    def __init__(self):
        super().__init__(0)
        self.delays = []

    def defer(self, seconds):
        self.delays.append(seconds)

    async def wait(self):
        pass


def settings_for(tmp_path, **changes):
    env = dict(CONTROLLER_MODE="llm", LLM_PROVIDER="nvidia", NVIDIA_API_KEY=KEY,
               LLM_MIN_REQUEST_INTERVAL="0")
    env.update(changes)
    return Settings.load(tmp_path / "missing", env)


def engine_with(settings, handler):
    engine = Engine(active_agents=["jay"])
    engine.controllers.update(groq_controllers(settings, engine.roster,
                                               GroqProvider(settings, httpx.MockTransport(handler))))
    engine.controllers["jay"].gate = Gate()
    return engine


def ok(content, usage=None):
    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}],
                                     "usage": usage if usage is not None else
                                     {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}})


def test_provider_selection_defaults_and_credential_isolation(tmp_path):
    settings = settings_for(tmp_path)
    assert settings.provider == "nvidia"
    assert settings.base_url == "https://integrate.api.nvidia.com/v1"
    assert settings.model == "meta/llama-3.3-70b-instruct"
    assert (settings.response_format, settings.reasoning_effort) == ("json_object", "default")
    assert settings.api_key == KEY and KEY not in repr(settings)
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        Settings.load(tmp_path / "missing", {"CONTROLLER_MODE": "llm", "LLM_PROVIDER": "nvidia",
                                             "GROQ_API_KEY": KEY})
    for override in (dict(LLM_RESPONSE_FORMAT="json_schema"), dict(LLM_REASONING_EFFORT="low"),
                     dict(LLM_PROVIDER="other")):
        with pytest.raises(ValueError):
            settings_for(tmp_path, **override)


def test_nim_reuses_the_chat_shape_without_groq_only_parameters(tmp_path):
    bodies = []
    def handler(request):
        assert str(request.url) == "https://integrate.api.nvidia.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer " + KEY
        body = json.loads(request.content)
        bodies.append(body)
        assert set(body) == {"model", "temperature", "max_tokens", "messages"}
        assert body["model"] == "meta/llama-3.1-8b-instruct"
        return ok(json.dumps({"action": "move", "target": "starting_office"}))
    engine = engine_with(settings_for(tmp_path, LLM_MODEL="meta/llama-3.1-8b-instruct"), handler)
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert bodies and engine.summary()["llm"]["total_tokens"] == 13
        assert KEY not in json.dumps(engine.summary())
    finally:
        engine.scheduler.close()


def test_fenced_json_is_unwrapped_but_invalid_actions_still_repaired(tmp_path):
    engine = engine_with(settings_for(tmp_path), lambda request: ok("```json\n{\"action\":\"move\",\"target\":\"starting_office\"}\n```"))
    try:
        assert engine.scheduler.step_decision()[1].ok
    finally:
        engine.scheduler.close()

    replies = iter([ok(json.dumps({"action": "unlock"})), ok(json.dumps({"action": "move", "target": "starting_office"}))])
    calls = []
    def handler(request):
        calls.append(1)
        return next(replies)
    engine = engine_with(settings_for(tmp_path, LLM_MAX_RETRIES="1"), handler)
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert len(calls) == 2
        assert engine.controllers["jay"].stats.history[0]["category"] == "invalid_action"
    finally:
        engine.scheduler.close()


def test_nim_rate_limit_without_headers_keeps_one_retry(tmp_path):
    replies = [httpx.Response(429, json={"error": {"message": "Too many requests"}}), ok(json.dumps({"action": "move", "target": "starting_office"}))]
    calls = []
    def handler(request):
        calls.append(1)
        return replies.pop(0)
    engine = engine_with(settings_for(tmp_path, LLM_MAX_RETRIES="1"), handler)
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert len(calls) == 2
        history = engine.scheduler.diagnostics("jay")["history"]
        assert history[0]["category"] == "rate_limit" and history[1]["status"] == "success"
    finally:
        engine.scheduler.close()


def test_nim_reports_its_own_name_on_auth_failure(tmp_path):
    engine = engine_with(settings_for(tmp_path),
                         lambda request: httpx.Response(401, json={"error": {"message": "invalid key"}}))
    try:
        result = engine.scheduler.step_decision()[1]
        assert not result.ok and "denied access" in result.message
        assert "NVIDIA NIM" in result.message and KEY not in result.message
        assert engine.scheduler.diagnostics("jay")["provider"] == "nvidia"
    finally:
        engine.scheduler.close()
