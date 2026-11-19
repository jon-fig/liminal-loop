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
