"""Milestone A: engine-owned exploration regions and persistent routes."""
import json

from liminal_loop.llm.controller import messages_for
from liminal_loop.simulation.engine import Engine
from liminal_loop.world.grid import routes_from


def prompt(engine, agent):
    return json.loads(messages_for(engine.context(agent))[1]["content"])


def test_regions_group_reachable_frontiers_with_direction_and_distance():
    engine = Engine()
    regions = engine.context("jay").regions
    assert regions
    assert [r["distance"] for r in regions] == sorted(r["distance"] for r in regions)
    assert len({r["id"] for r in regions}) == len({tuple(r["at"]) for r in regions}) == len(regions)
    assert all(r["direction"] in "NSEW" and r["unexplored"] > 0 for r in regions)
    memory = engine.memory["jay"]
    reachable = routes_from(engine.positions["jay"], memory.walkable.__contains__)
    assert all(tuple(r["at"]) in reachable for r in regions)
    view = prompt(engine, "jay")
    assert [r["at"] for r in view["regions"]] == view["frontiers"]


def test_explore_crosses_a_room_boundary_in_one_decision():
    engine = Engine(active_agents=["jay"])
    engine.positions["jay"] = (17, 14)
    region = max(engine.context("jay").regions, key=lambda r: r["distance"])
    tick = engine.tick
    result = engine.act("jay", {"action": "explore", "region_id": region["id"]})
    assert result.ok and result.observation["arrived"]
    assert result.observation["goal"] == region["id"]
    assert engine.positions["jay"] == tuple(region["at"])
    assert engine.tick == tick + 1
    assert engine.context("jay").navigation["recent"][-1]["outcome"] == "arrived"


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
    region = engine.context("jay").regions[0]
    engine.act("jay", {"action": "explore", "region_id": region["id"]})
    goals = prompt(engine, "jay")["recent_goals"]
    assert goals[-1]["goal"] == region["id"] and goals[-1]["outcome"] == "arrived"
