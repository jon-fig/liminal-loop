import json

import httpx

from liminal_loop.llm.controller import groq_controllers, messages_for
from liminal_loop.llm.provider import GroqProvider
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Engine
from liminal_loop.world.grid import neighbors, routes_from


def personal(engine, agent):
    return json.loads(messages_for(engine.context(agent))[1]["content"])


def test_private_prompt_excludes_navigation_cells():
    engine = Engine()
    for agent in engine.profiles:
        prompt = personal(engine, agent)
        assert {r["id"] for r in prompt["regions"]} == set(engine.map.rooms.values())
        assert not {"frontiers", "approaches", "adjacent_steps", "visible_walkable", "position"} & prompt.keys()


def test_outgoing_questions_outlive_result_window_without_implying_receipt():
    engine = Engine()
    engine.positions["mark"] = (35, 4)
    questions = ["Where is the exit?", "Have you seen a way out?"]
    for message in questions:
        engine.act("jay", dict(action="speak", message=message))
    for _ in range(6):
        engine.act("jay", dict(action="wait"))
    assert [r["message"] for r in personal(engine, "jay")["said"]] == questions
    assert not personal(engine, "jay")["heard"]
    assert [(r["speaker"], r["message"]) for r in personal(engine, "stan")["heard"]] == [
        ("jay", q) for q in questions]
    assert not personal(engine, "mark")["heard"]


def test_mock_frontier_discovery_reading_and_recovery():
    engine = Engine(active_agents=["jay"])
    engine.positions["jay"] = (13, 14)
    # One walk discovers the record; no incidental sighting may end the route.
    moved = engine.act("jay", {"action": "move_to", "target": [15, 10]})
    assert moved.ok and moved.observation["arrived"]
    assert engine.recent_results["jay"][-1]["discovered"] == ["release_record"]
    assert engine.tick == 1

    prompts = []
    actions = iter([
        dict(action="investigate", target="release_record"),
        dict(action="move", target="missing"),
        dict(action="move", target="corridor"),
    ])

    def reply(request):
        view = json.loads(json.loads(request.content)["messages"][1]["content"])
        prompts.append(view)
        action = next(actions)
        if action["action"] == "explore":
            action = dict(action="explore", region_id=view["regions"][0]["id"])
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps(action)}}]})

    settings = Settings(mode="llm", api_key="mock", min_interval=0, max_retries=0)
    provider = GroqProvider(settings, httpx.MockTransport(reply))
    engine.controllers.update(groq_controllers(settings, engine.profiles, provider))
    try:
        results = [engine.scheduler.step_decision()[1] for _ in range(3)]
        assert prompts[0]["last_result"]["discovered"] == ["release_record"]
        assert "new_tiles" not in prompts[0]["last_result"]
        assert prompts[1]["readings"]["release_record"] == "June 14, 1968"
        assert not results[1].ok and results[1].observation["reason"] == "unknown_region"
        assert results[2].ok and prompts[2]["last_result"]["reason"] == "unknown_region"
        assert prompts[2]["regions"] and results[2].observation["target"]
        assert engine.controllers["jay"].stats.history[-1]["feedback_ticks"] == [1, 2, 3]
        assert [r["world_tick"] for r in engine.controllers["jay"].stats.history] == [2, 3, 4]
        assert len(prompts) == 3 and engine.tick == 4
    finally:
        engine.scheduler.close()


def test_unknown_fixtures_are_private_and_interact_requires_range():
    engine = Engine()
    for action in ("inspect", "interact"):
        for fixture in ("release_record", "absent"):
            result = engine.act("jay", dict(action=action, object_id=fixture))
            assert result.observation == {"reason": "target_not_visible"}
    result = engine.act("jay", dict(action="interact", object_id="eden_painting"))
    assert result.observation == {"reason": "target_out_of_range"}
    assert not engine.memory["jay"].inspections and not engine.memory["jay"].documents


def test_manual_takeover_activity_at_two_display_sizes(monkeypatch):
    import pygame
    from liminal_loop.rendering.inspector import TABS
    from liminal_loop.rendering.viewer import Viewer

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pygame.init()
    engine = Engine()
    try:
        viewer = Viewer(engine)
        engine.start_action("jay", dict(action="move_to", target=(7, 11)))
        viewer.manual(dict(action="move_to", target=(7, 14)))
        interrupted, arrived = engine.recent_results["jay"]
        assert interrupted["message"] == "Overseer took control"
        assert interrupted["position"] == arrived["start"] == (7, 13)
        assert arrived["position"] == engine.positions["jay"] == (7, 14)
        assert not engine.movement and not engine.scheduler.running
        viewer.inspector.open = True
        viewer.inspector.select_tab(TABS.index("Activity"))
        for size in [(640, 480), (1200, 734)]:
            viewer.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            viewer.fit()
            viewer.draw()
    finally:
        pygame.quit()
