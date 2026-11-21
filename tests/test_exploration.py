"""Milestone A: engine-owned exploration regions and persistent routes."""
import json

from liminal_loop.llm.controller import messages_for
from liminal_loop.simulation.engine import Engine
from liminal_loop.world.grid import routes_from


def prompt(engine, agent):
    return json.loads(messages_for(engine.context(agent))[1]["content"])


def test_regions_are_canonical_and_record_visits():
    engine = Engine()
    regions = engine.context("jay").regions
    assert {r["id"] for r in regions} == set(engine.map.rooms.values())
    assert [r["id"] for r in regions if r["visited"]] == ["starting_office"]
    assert all(set(r) == {"id", "visited", "reachable"} for r in regions)
    assert "frontiers" not in prompt(engine, "jay")


def test_move_crosses_a_room_boundary_in_one_decision():
    engine = Engine(active_agents=["jay"])
    result = engine.act("jay", {"action": "move", "target": "corridor"})
    assert result.ok and result.observation["status"] == "completed"
    assert engine.observe("jay")["room"] == "corridor"
    assert engine.tick == 1
    before = engine.positions["jay"]
    result = engine.act("jay", {"action": "move", "target": "corridor"})
    assert result.observation["reason"] == "already_in_region"
    assert engine.positions["jay"] == before


def test_route_replans_around_an_occupant_without_a_new_decision():
    engine = Engine()
    engine.start_action("jay", {"action": "move_to", "target": (10, 14)})
    engine.positions["mark"] = engine.movement.steps[0]
    result = engine.continue_move()
    assert result.ok and engine.movement and engine.movement.replans == 1
    assert engine.positions["jay"] != engine.positions["mark"]
    while engine.movement:
        result = engine.continue_move()
    assert result.observation["arrived"] and engine.positions["jay"] == (10, 14)


def test_unknown_region_is_rejected_with_available_regions():
    engine = Engine(active_agents=["jay"])
    result = engine.act("jay", {"action": "explore", "region_id": "r999-999"})
    assert not result.ok and result.observation["reason"] == "region_unknown"
    assert result.observation["regions"] and "r999-999" not in result.observation["regions"]
    assert engine.context("jay").navigation["recent"][-1]["outcome"] == "region_unknown"


def test_move_to_a_fixture_tile_becomes_an_inspection():
    engine = Engine()
    result = engine.act("jay", {"action": "move_to", "target": [9, 8]})
    assert result.ok and result.observation["id"] == "eden_painting"
    assert engine.positions["jay"] == (9, 9)
    assert engine.notes["jay"]["eden_painting"]


def test_goal_history_reaches_the_next_prompt():
    engine = Engine(active_agents=["jay"])
    engine.act("jay", {"action": "move", "target": "corridor"})
    result = prompt(engine, "jay")["last_result"]
    assert result["target"] == "corridor" and result["status"] == "completed"
