"""Round 5 automated validation for The Crossing."""

import pytest

from liminal_loop.crossing.controller import OfflineController
from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.level import (
    FIRST_STEPS,
    LEVEL_REGISTRY,
    get_level,
    level_ids,
    list_levels,
    load_level,
    validate_level,
)
from liminal_loop.crossing.observation import build_observation
from liminal_loop.crossing.scheduler import CrossingScheduler


def _offline_engine(level="first_steps", progression=False):
    e = Engine(level=level, progression=progression)
    sched = e.scheduler
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    return e, sched


def test_level_registry_unique_and_ordered():
    ids = level_ids()
    assert len(ids) == 4
    assert len(ids) == len(set(ids))
    assert [l.id for l in list_levels()] == ["first_steps", "the_ascent", "the_detour", "common_ground"]
    assert set(LEVEL_REGISTRY) == {"first_steps", "the_ascent", "the_detour", "common_ground"}


def test_level_validation_rejects_embedded_spawn():
    from liminal_loop.crossing.level import Level
    bad = Level(
        id="bad",
        name="Bad",
        solids=[(0.0, 480.0, 224.0, 128.0), (32.0, 448.0, 10.0, 10.0)],
        platforms=[],
        start_terrain=[(0.0, 480.0, 224.0, 128.0)],
        destination_terrain=[(736.0, 480.0, 224.0, 128.0)],
        spawns={"jay": (32.0, 448.0), "mark": (64.0, 448.0), "stan": (96.0, 448.0)},
        exit_region=(784.0, 448.0, 64.0, 32.0),
        fall_boundary=620.0,
        pit_bounds=(224.0, 736.0),
        progression=9,
    )
    with pytest.raises(ValueError):
        validate_level(bad)


def test_first_steps_geometry_preserved():
    assert FIRST_STEPS.id == "first_steps"
    assert FIRST_STEPS.name == "First Steps"
    assert len(FIRST_STEPS.platforms) == 2
    assert len(FIRST_STEPS.spawns) == 3


def test_level_selection_and_state_reset():
    e = Engine()
    e.agent_memories["jay"].recent_actions.append({"action": "walk"})
    e.change_level("the_ascent")
    assert e.level_id == "the_ascent"
    assert e.level_name == "The Ascent"
    assert e.attempt_number == 1
    assert list(e.agent_memories["jay"].recent_actions) == []
    assert e.memory_archive["jay"] and e.memory_archive["jay"][-1]["level"] == "first_steps"


def test_observations_are_level_aware():
    for level_id in level_ids():
        e = Engine(level=level_id)
        obs = build_observation(e, "jay")
        assert obs["level"] == level_id
        assert obs["level_name"] == e.level_name
        assert "platforms" in obs
        assert "exit_region" in obs


def test_shared_reset_on_additional_levels():
    for level_id in ("the_ascent", "the_detour"):
        e = Engine(level=level_id)
        body = e.agents["jay"]
        body.y = 650.0
        body.grounded = False
        e.step()
        assert e.attempt_number == 2


def test_level_transition_invalidates_pending():
    e, sched = _offline_engine()
    sched.pending = object()
    sched.pending_agent = "jay"
    sched.pending_invalidated = False
    e.change_level("the_ascent")
    assert sched.pending_invalidated is True


def test_campaign_statistics_preserved_across_levels():
    e, sched = _offline_engine(progression=True)
    sched.run_headless(max_decisions=1000, progression=True)
    assert e.campaign_completed is True
    assert len(e.level_summaries) == 3
    assert e.total_decisions > 0
    assert e.total_ticks > 0


def test_completion_summary_accuracy():
    e, sched = _offline_engine("first_steps")
    sched.run_headless(max_decisions=200)
    assert e.completed is True
    summary = e.level_completion_summary
    assert summary is not None
    assert summary["level_id"] == "first_steps"
    assert summary["failed_attempts"] == 0
    assert summary["total_decisions"] == 46
    assert summary["physics_ticks"] == 574


def test_geometry_diagnostics_data():
    e = Engine(level="the_detour")
    data = e.geometry_debug_data()
    assert "agents" in data
    assert "solids" in data
    assert "platforms" in data
    assert "exit_region" in data
    assert "fall_boundary" in data


def test_prompt_size_diagnostics():
    e = Engine(level="the_ascent")
    report = e.prompt_size_report()
    assert report["system_prompt_characters"] > 0
    assert report["observation_characters"] > 0
    assert report["total_request_characters"] > 0
    assert "estimated_tokens" in report


def test_offline_traversal_first_steps():
    e, sched = _offline_engine("first_steps")
    sched.run_headless(max_decisions=200)
    assert e.completed is True
    assert e.failed_attempts == 0
    assert e.total_decisions == 46
    assert e.total_ticks == 574


def test_offline_traversal_ascent():
    e, sched = _offline_engine("the_ascent")
    sched.run_headless(max_decisions=200)
    assert e.completed is True
    assert e.failed_attempts == 0


def test_offline_traversal_detour_and_leftward():
    e, sched = _offline_engine("the_detour")
    leftward = {"seen": False}

    orig = sched.step_decision

    def wrapped():
        result = orig()
        if result is not None:
            _, outcome = result
            action = getattr(outcome, "action", None) or {}
            if isinstance(action, dict) and action.get("direction") == "left":
                leftward["seen"] = True
        return result

    sched.step_decision = wrapped
    sched.run_headless(max_decisions=200)
    assert e.completed is True
    assert e.failed_attempts == 0
    assert leftward["seen"] is True


def test_bounded_headless_execution():
    e, sched = _offline_engine("first_steps")
    sched.run_headless(max_decisions=5)
    assert e.total_decisions <= 5
    assert e.termination_reason in {"decision_limit_reached", "completed", "no_progress"}


def test_registry_annex_importable():
    from liminal_loop.simulation.engine import Engine as RegistryEngine

    re = RegistryEngine()
    assert hasattr(re, "positions")
    assert hasattr(re, "complete")

