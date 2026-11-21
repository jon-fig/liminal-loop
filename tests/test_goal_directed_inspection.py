import json
from unittest.mock import patch

import httpx
import pytest

from liminal_loop.llm.controller import groq_controllers, messages_for
from liminal_loop.llm.provider import GroqProvider
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Door, Engine
from liminal_loop.simulation.memory import AgentMemory
from liminal_loop.world.grid import distance


def inspect(key):
    return {"action": "inspect", "object_id": key}


def test_one_model_request_walks_from_spawn_and_reads_painting_once():
    engine = Engine()
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        content = json.dumps({"proposal": dict(action="investigate", target="eden_painting", input=None)})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]})

    settings = Settings(mode="llm", api_key="mock", min_interval=0, max_retries=0, response_format="json_schema")
    provider = GroqProvider(settings, httpx.MockTransport(respond))
    engine.controllers.update(groq_controllers(settings, engine.profiles, provider))
    scheduler = engine.scheduler
    try:
        with (patch.object(AgentMemory, "read", autospec=True, side_effect=AgentMemory.read) as read,
              patch.object(engine.puzzle, "on_action", wraps=engine.puzzle.on_action) as on_action):
            path = [engine.positions["jay"]]
            scheduler.resume()
            scheduler.update(scheduler.interval)
            for _ in range(40):
                scheduler.update(0)
            assert engine.movement
            path.append(engine.positions["jay"])
            while engine.movement:
                assert not engine.notes["jay"] and not engine.recent_results["jay"]
                scheduler.update(scheduler.interval)
                path.append(engine.positions["jay"])

            assert len(requests) == engine.controllers["jay"].stats.requests == engine.tick == 1
            assert path[0] == (7, 14) and path[-1] == (9, 9) and len(path) == 8
            assert all(distance(a, b) == 1 for a, b in zip(path, path[1:]))
            assert all(engine.map.floor(p) for p in path)
            read.assert_called_once()
            on_action.assert_called_once()
            assert scheduler.next_agent == "mark"
            assert not engine.notes["mark"] and not engine.notes["stan"]
            prompt = json.loads(messages_for(engine.context("jay"))[1]["content"])
            assert prompt["last_result"]["ok"] and prompt["last_result"]["target"] == "eden_painting"
            assert prompt["readings"]["eden_painting"] == engine.notes["jay"]["eden_painting"]
    finally:
        scheduler.close()


def test_remembered_record_behind_wall_requires_personal_discovery():
    engine = Engine()
    engine.positions["jay"] = (17, 12)
    assert "release_record" in engine.context("jay").knowledge["locations"]
    engine.positions["jay"] = (21, 10)
    assert engine.map.fixtures["release_record"].pos not in engine.visible("jay")
    assert not engine.notes["jay"]

    # Mark cannot use Jay's discovery, or distinguish the real ID from a guess.
    before = engine.positions["mark"]
    real = engine.act("mark", inspect("release_record"))
    invented = engine.act("mark", inspect("invented"))
    assert real == invented and real.observation == {"reason": "target_not_visible"}
    assert engine.positions["mark"] == before
    result = engine.act("jay", inspect("release_record"))
    assert result.ok and result.observation["id"] == "release_record"
    assert engine.positions["jay"] == (16, 11) and not engine.notes["mark"]


def test_occupied_nearest_approach_uses_shortest_available_alternative():
    engine = Engine()
    engine.positions.update(jay=(14, 10), mark=(15, 10))
    position = engine.positions["jay"]
    result = engine.start_action("jay", inspect("release_record"))
    steps = 0
    while True:
        current = engine.positions["jay"]
        assert distance(position, current) == 1 and current != engine.positions["mark"]
        steps += 1
        if not engine.movement:
            break
        position = current
        result = engine.continue_move()
    assert result.ok and current in {(16, 9), (16, 11)} and steps == 3


def test_incidental_discoveries_are_learned_during_remembered_inspection():
    engine = Engine(active_agents=["jay"])
    engine.positions["jay"] = (30, 4)
    engine.context("jay")  # See the locked door before the cycle resets.
    engine.reset()
    memory = engine.memory["jay"]
    assert "left" in memory.locations and "corridor" not in memory.visited_rooms
    assert "release_record" not in memory.locations
    result = engine.act("jay", inspect("left"))
    assert result.ok and result.observation["state"] == Door.LOCKED
    assert engine.positions["jay"] == (30, 4) and engine.tick == 1
    assert "corridor" in memory.visited_rooms and "release_record" in memory.locations
    assert not memory.documents and not engine.escaped


@pytest.mark.parametrize("blocks", [1, 3])
def test_dynamic_occupants_trigger_bounded_replanning(blocks):
    engine = Engine()
    engine.start_action("jay", inspect("eden_painting"))
    for _ in range(blocks):
        engine.positions["mark"] = engine.movement.steps[0]
        result = engine.continue_move()
        assert engine.positions["jay"] != engine.positions["mark"]
    while engine.movement:
        result = engine.continue_move()
    assert engine.tick == 1 and len(engine.recent_results["jay"]) == 1
    if blocks == 1:
        assert result.ok and result.observation["id"] == "eden_painting"
    else:
        assert not result.ok and result.observation["reason"] == "inspection_unreachable"
        assert not engine.notes["jay"] and not engine.puzzle.signals


def test_unreachable_approach_fails_without_disclosing_contents():
    engine = Engine()
    engine.positions["mark"] = (9, 9)  # Only walkable approach to the painting.
    result = engine.act("jay", inspect("eden_painting"))
    assert not result.ok and result.observation["reason"] == "inspection_unreachable"
    assert engine.positions["jay"] == (7, 14) and not engine.movement
    assert not engine.notes["jay"] and not engine.puzzle.signals


def test_inspection_route_respects_the_current_door_state():
    engine = Engine()
    engine.positions["jay"] = (30, 2)  # The threshold connects to the office through the left door.
    for state in (Door.LOCKED, Door.CLOSED):
        engine.doors["left"] = state
        result = engine.act("jay", inspect("eden_painting"))
        assert not result.ok and result.observation["reason"] == "inspection_unreachable"
        assert engine.positions["jay"] == (30, 2) and not engine.notes["jay"]
    engine.doors["left"] = Door.OPEN
    assert engine.act("jay", inspect("eden_painting")).ok
    assert engine.positions["jay"] == (9, 9)


@pytest.mark.parametrize("cancel", ["reset", "overseer"])
def test_cancelling_travel_discards_the_pending_inspection(cancel):
    engine = Engine()
    engine.start_action("jay", inspect("eden_painting"))
    assert engine.movement and not engine.notes["jay"]
    if cancel == "reset":
        engine.reset()
    else:
        engine.overseer_place(-1, "?")
        cancelled = engine.context("jay").last_result
        assert not cancelled["ok"] and cancelled["observation"]["status"] == "interrupted"
    assert not engine.movement
    engine.scheduler.step_decision({"jay": {"action": "wait"}})
    assert not engine.memory["jay"].inspections and not engine.notes["jay"] and not engine.puzzle.signals


def test_visibility_is_rechecked_at_arrival_before_reading():
    engine = Engine()
    engine.start_action("jay", inspect("eden_painting"))
    while len(engine.movement.steps) > 1:
        engine.continue_move()
    engine.profiles["jay"]["vision_radius"] = 0
    result = engine.continue_move()
    assert not result.ok and result.observation["reason"] == "target_not_visible"
    assert not engine.movement and not engine.notes["jay"] and not engine.puzzle.signals


def test_can_inspect_open_door_underfoot_without_moving():
    engine = Engine()
    engine.doors["left"] = Door.OPEN
    engine.positions["jay"] = (30, 3)
    result = engine.start_action("jay", inspect("left"))
    assert result.ok and result.observation["state"] == Door.OPEN
    assert engine.positions["jay"] == (30, 3) and not engine.movement
