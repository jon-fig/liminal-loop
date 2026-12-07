"""Gemini REST requests are checked with an in-memory transport."""
import json

import httpx
import pytest

from liminal_loop.llm.controller import RequestGate, groq_controllers
from liminal_loop.llm.provider import GroqProvider
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Engine

KEY = "gemini-mock-credential-for-unit-tests"
ACTION = json.dumps({"action": "move", "target": "starting_office"})


class Gate(RequestGate):
    def __init__(self):
        super().__init__(0)

    async def wait(self):
        pass


def settings_for(tmp_path, **changes):
    env = dict(CONTROLLER_MODE="llm", LLM_PROVIDER="gemini", GEMINI_API_KEY=KEY,
               LLM_MIN_REQUEST_INTERVAL="0")
    env.update(changes)
    return Settings.load(tmp_path / "missing", env)


def engine_with(settings, handler):
    engine = Engine(active_agents=["jay"])
    engine.controllers.update(groq_controllers(settings, engine.roster,
        GroqProvider(settings, httpx.MockTransport(handler))))
    engine.controllers["jay"].gate = Gate()
    return engine


def test_gemini_settings_and_rest_request_shape(tmp_path):
    settings = settings_for(tmp_path)
    assert settings.model == "gemini-3.8-flash"
    assert settings.base_url == "https://generativelanguage.googleapis.com/v1beta"
    assert settings.response_format == "json_object" and settings.reasoning_effort == "default"
    assert settings.api_key == KEY and KEY not in repr(settings)
    seen = []

    def handler(request):
        assert request.url.path == "/v1beta/models/gemini-3.8-flash:generateContent"
        assert request.headers["x-goog-api-key"] == KEY
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert set(body) == {"contents", "systemInstruction", "generationConfig"}
        assert body["contents"][0]["role"] == "user"
        assert body["systemInstruction"]["parts"][0]["text"].startswith("You are a person")
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert KEY not in request.content.decode()
        seen.append(body)
        return httpx.Response(200, json={
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ACTION}]}}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5, "totalTokenCount": 17},
        })

    engine = engine_with(settings, handler)
    try:
        assert engine.scheduler.step_decision()[1].ok
        assert seen
        assert engine.summary()["llm"]["total_tokens"] == 17
        assert KEY not in json.dumps(engine.summary())
    finally:
        engine.scheduler.close()


def test_gemini_auth_error_is_safe_and_named(tmp_path):
    engine = engine_with(settings_for(tmp_path), lambda request: httpx.Response(
        401, json={"error": {"code": 401, "message": "API key rejected"}}))
    try:
        result = engine.scheduler.step_decision()[1]
        assert not result.ok
        assert "Gemini" in result.message and "denied access" in result.message
        assert KEY not in result.message
        assert engine.scheduler.diagnostics("jay")["provider"] == "gemini"
    finally:
        engine.scheduler.close()


def test_gemini_provider_needs_its_own_key(tmp_path):
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        Settings.load(tmp_path / "missing", {"CONTROLLER_MODE": "llm", "LLM_PROVIDER": "gemini",
                                               "GROQ_API_KEY": KEY})
