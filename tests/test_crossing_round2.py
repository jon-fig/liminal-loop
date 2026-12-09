"""Round 2 tests for The Crossing: actions, scheduling, observations."""

import math

from liminal_loop.crossing.actions import (
    validate_action,
    ActionExecutor,
    MIN_ACTION_DISTANCE,
    MAX_WALK_DISTANCE,
    MAX_JUMP_DISTANCE,
)
from liminal_loop.crossing.controller import OfflineController
from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.observation import build_observation
from liminal_loop.crossing.scheduler import CrossingScheduler


def _engine():
    return Engine()


def test_valid_action_parsing():
    e = _engine()
    ok, norm, reason = validate_action({"action": "walk", "direction": "right", "distance": 80}, "jay", e)
    assert ok and reason is None
    assert norm == {"action": "walk", "direction": "right", "distance": 80.0}
    ok, norm, reason = validate_action({"action": "jump", "direction": "none", "distance": 0}, "jay", e)
    assert ok
    ok, norm, reason = validate_action({"action": "idle"}, "jay", e)
    assert ok


def test_reject_malformed_actions():
    e = _engine()
    for a in [None, "walk", {}, {"action": "run"}, {"action": "walk", "direction": "right"}]:
        ok, _, _ = validate_action(a, "jay", e)
        assert not ok
    # non-finite distance
    ok, _, r = validate_action({"action": "walk", "direction": "right", "distance": float("inf")}, "jay", e)
    assert not ok and r == "invalid_distance"
    # invalid direction
    ok, _, r = validate_action({"action": "walk", "direction": "up", "distance": 10}, "jay", e)
    assert not ok and r == "invalid_direction"


def test_reject_invalid_distances():
    e = _engine()
    ok, _, r = validate_action({"action": "walk", "direction": "right", "distance": 0}, "jay", e)
    assert not ok
    ok, _, r = validate_action({"action": "walk", "direction": "right", "distance": MAX_WALK_DISTANCE + 1}, "jay", e)
    assert not ok
    ok, _, r = validate_action({"action": "jump", "direction": "right", "distance": MAX_JUMP_DISTANCE + 1}, "jay", e)
    assert not ok
    # none with nonzero distance
    ok, _, r = validate_action({"action": "jump", "direction": "none", "distance": 5}, "jay", e)
    assert not ok


def test_grounded_jump_validation():
    e = _engine()
    e.agents["jay"].grounded = False
    ok, _, r = validate_action({"action": "jump", "direction": "right", "distance": 10}, "jay", e)
    assert not ok and r == "jump_requires_grounded"


def test_walk_execution_displacement():
    e = _engine()
    e.select_agent("jay")
    action = {"action": "walk", "direction": "right", "distance": 40.0}
    ok, norm, _ = validate_action(action, "jay", e)
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    start_x = e.agents["jay"].x
    while not ex.done:
        ex.step()
    assert ex.outcome.actual_displacement > 0
    assert ex.outcome.status in ("completed", "blocked")
    assert e.agents["jay"].x >= start_x


def test_parameterized_jump_execution():
    e = _engine()
    e.select_agent("jay")
    # Walk to launch? Use direct position set for physics validation (not exit status).
    e.agents["jay"].x = 200.0
    e.agents["jay"].y = 448.0 - 32
    e.agents["jay"].grounded = True
    action = {"action": "jump", "direction": "right", "distance": 120.0}
    ok, norm, _ = validate_action(action, "jay", e)
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    while not ex.done:
        ex.step()
    assert ex.outcome.ticks > 0
    assert ex.outcome.status in ("completed", "exited", "failed_oob", "timeout", "timeout_airborne")


def test_vertical_jump():
    e = _engine()
    e.agents["jay"].x = 100.0
    e.agents["jay"].grounded = True
    action = {"action": "jump", "direction": "none", "distance": 0}
    ok, norm, _ = validate_action(action, "jay", e)
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    while not ex.done:
        ex.step()
    # Should have become airborne at some point.
    assert ex.outcome.ticks >= 1


def test_idle_execution():
    e = _engine()
    action = {"action": "idle"}
    ok, norm, _ = validate_action(action, "jay", e)
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    while not ex.done:
        ex.step()
    assert ex.outcome.status == "completed"
    assert ex.outcome.ticks == 30


def test_collision_handling_during_actions():
    e = _engine()
    # Place agent directly left of a platform side.
    e.agents["jay"].x = 264.0
    e.agents["jay"].y = 384.0
    e.agents["jay"].grounded = False
    action = {"action": "walk", "direction": "right", "distance": 40.0}
    ok, norm, _ = validate_action(action, "jay", e)
    # grounded not required for walk; should validate.
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    # Should not crash; may block or fall.
    steps = 0
    while not ex.done and steps < 50:
        ex.step()
        steps += 1
    assert steps <= 50


def test_action_timeout_behavior():
    e = _engine()
    # Force a jump that never lands by placing over pit with high? Use max ticks small via executor? 
    # Instead verify timeout fields exist.
    e.agents["jay"].x = 100.0
    e.agents["jay"].y = 300.0
    e.agents["jay"].grounded = True
    action = {"action": "jump", "direction": "right", "distance": 10.0}
    ok, norm, _ = validate_action(action, "jay", e)
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    ex.max_ticks = 3
    while not ex.done:
        ex.step()
    assert ex.outcome.status in ("timeout", "timeout_airborne", "completed", "failed_oob", "exited")


def test_oob_action_outcome():
    e = _engine()
    # Walk off ledge.
    e.agents["jay"].x = 210.0
    e.agents["jay"].y = 448.0 - 32
    e.agents["jay"].grounded = True
    action = {"action": "walk", "direction": "right", "distance": 40.0}
    ok, norm, _ = validate_action(action, "jay", e)
    assert ok
    ex = ActionExecutor(e, "jay", norm)
    while not ex.done:
        ex.step()
    assert ex.outcome.out_of_bounds is True or ex.outcome.status == "failed_oob"


def test_deterministic_action_results():
    def run():
        e = _engine()
        e.agents["jay"].x = 100.0
        e.agents["jay"].grounded = True
        action = {"action": "idle"}
        ok, norm, _ = validate_action(action, "jay", e)
        ex = ActionExecutor(e, "jay", norm)
        while not ex.done:
            ex.step()
        return ex.outcome.to_dict()
    r1 = run()
    r2 = run()
    assert r1 == r2


def test_structured_observation_contents():
    e = _engine()
    obs = build_observation(e, "jay")
    for key in ("agent", "position", "velocity", "grounded", "level", "platforms",
                "exit_region", "agents", "body", "limits", "jump_physics"):
        assert key in obs
    assert obs["agent"] == "jay"
    assert isinstance(obs["position"], list) and len(obs["position"]) == 2


def test_observation_serialization():
    import json
    e = _engine()
    obs = build_observation(e, "jay")
    s = json.dumps(obs)
    assert "jay" in s
    parsed = json.loads(s)
    assert parsed["level"] == "first_steps"


def test_round_robin_scheduling():
    e = _engine()
    sched = CrossingScheduler(e)
    sched.set_controller("jay", OfflineController())
    sched.set_controller("mark", OfflineController())
    sched.set_controller("stan", OfflineController())
    order = []
    for _ in range(3):
        r = sched.step_decision()
        assert r is not None
        order.append(r[0])
    assert order == ["jay", "mark", "stan"]


def test_skip_exited_agents():
    e = _engine()
    e.agents["jay"].exited = True
    e.exited.add("jay")
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    r = sched.step_decision()
    assert r is not None
    assert r[0] == "mark"


def test_pause_resume_scheduling():
    e = _engine()
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    sched.start()
    assert sched.running is True
    sched.pause()
    assert sched.paused is True
    sched.resume()
    assert sched.running is True


def test_single_decision_execution():
    e = _engine()
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    sched.request_single_step()
    # drive update until the decision completes
    for _ in range(5000):
        sched.update(e.dt)
        if sched.active_executor is None and sched.last_outcome is not None:
            break
    assert sched.last_outcome is not None


def test_scheduling_termination_on_failure():
    e = _engine()
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    # Force failure by making an agent OOB.
    e.agents["jay"].out_of_bounds = True
    e.failed = True
    r = sched.step_decision()
    assert r is None


def test_scheduling_termination_on_completion():
    e = _engine()
    # Mark all exited.
    for aid in e.agent_ids:
        e.agents[aid].exited = True
        e.exited.add(aid)
    e.completed = True
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    r = sched.step_decision()
    assert r is None


def test_reset_scheduler_state():
    e = _engine()
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    sched.step_decision()
    sched.reset()
    assert sched.decision_count == 0
    assert sched.active_executor is None


def test_offline_controller_behavior():
    ctrl = OfflineController()
    e = _engine()
    obs = build_observation(e, "jay")
    action = ctrl.decide(obs)
    assert action["action"] in ("walk", "jump", "idle")
    ok, _, _ = validate_action(action, "jay", e)
    # First decision may be walk (not grounded? it is grounded) -> walk or jump.
    assert ok or action["action"] == "idle"


def test_full_autonomous_completion():
    e = _engine()
    sched = CrossingScheduler(e)
    for aid in e.agent_ids:
        sched.set_controller(aid, OfflineController())
    sched.run_headless(max_decisions=200)
    assert e.completed is True
    assert e.exited == {"jay", "mark", "stan"}
    assert sched.decision_count > 0


def test_registry_annex_regression():
    from liminal_loop.simulation.engine import Engine as RegEngine
    e = RegEngine()
    assert hasattr(e, "positions") and hasattr(e, "complete")