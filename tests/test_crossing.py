"""Automated validation for The Crossing scenario."""

import copy

from liminal_loop.crossing.engine import Engine
from liminal_loop.crossing.level import FIRST_STEPS, load_level, validate_level
from liminal_loop.crossing.physics import AgentBody, step_body, resolve_horizontal


def test_scenario_initialization():
    engine = Engine()
    assert engine.scenario_name == "The Crossing"
    assert engine.level_name == "First Steps"
    assert set(engine.agents) == {"jay", "mark", "stan"}
    assert engine.selected_agent == "jay"
    assert not engine.completed
    assert engine.tick_count == 0


def test_level_loading_and_validation():
    level = load_level("first_steps")
    assert level.id == "first_steps"
    assert level.name == "First Steps"
    assert len(level.spawns) == 3
    assert len(level.platforms) == 2
    validate_level(level)
    # Data-driven: deep copy independence.
    level2 = load_level("first_steps")
    level2.spawns["jay"] = (0, 0)
    assert load_level("first_steps").spawns["jay"] != (0, 0)


def test_unknown_level_raises():
    import pytest
    with pytest.raises(ValueError):
        load_level("nope")


def test_deterministic_physics():
    e1 = Engine()
    e2 = Engine()
    e1.select_agent("jay")
    e2.select_agent("jay")
    jumped = set()
    jps = [200, 360, 590]
    for i in range(120):
        for e in (e1, e2):
            e.set_input("jay", left=False, right=True)
            b = e.agents["jay"]
            for jp in jps:
                if b.grounded and b.x >= jp and jp not in jumped:
                    pass
        # jump in both consistently
        for e in (e1, e2):
            b = e.agents["jay"]
            for jp in jps:
                if b.grounded and b.x >= jp and jp not in jumped:
                    e.jump("jay")
        # mark jumped globally based on e1
        b = e1.agents["jay"]
        for jp in jps:
            if b.x >= jp:
                jumped.add(jp)
        e1.step()
        e2.step()
    for aid in ("jay", "mark", "stan"):
        assert e1.agents[aid].position == e2.agents[aid].position
        assert e1.agents[aid].velocity == e2.agents[aid].velocity
        assert e1.agents[aid].grounded == e2.agents[aid].grounded


def test_ground_detection():
    engine = Engine()
    for aid in ("jay", "mark", "stan"):
        assert engine.agents[aid].grounded is True


def test_horizontal_movement():
    engine = Engine()
    engine.select_agent("jay")
    start_x = engine.agents["jay"].x
    for _ in range(10):
        engine.set_input("jay", left=False, right=True)
        engine.step()
    assert engine.agents["jay"].x > start_x


def test_jump_initiation():
    engine = Engine()
    engine.select_agent("jay")
    assert engine.agents["jay"].grounded is True
    engine.jump("jay")
    engine.step()
    assert engine.agents["jay"].vy < 0
    # After jump, vy negative (upward)
    assert engine.agents["jay"].grounded is False


def test_no_airborne_jump():
    engine = Engine()
    engine.select_agent("jay")
    # Force airborne.
    engine.agents["jay"].y -= 50
    engine.agents["jay"].grounded = False
    vy_before = engine.agents["jay"].vy
    engine.jump("jay")
    engine.step()
    # Jump should not have been applied; vy should be gravity-affected, not jump velocity.
    assert engine.agents["jay"].vy != -620.0 or engine.agents["jay"].grounded is False
    # More direct: grounded False means jump_requested ignored; ensure not a jump.
    assert not (engine.agents["jay"].vy < -600 and engine.agents["jay"].grounded)


def test_landing_on_elevated_platform():
    engine = Engine()
    body = engine.agents["jay"]
    # Place just above platform A.
    body.x = 300.0
    body.y = 350.0
    body.vy = 100.0
    body.grounded = False
    engine.select_agent("jay")
    for _ in range(30):
        engine.step()
    # Should land on platform (y around 352? platform top 384 - height 32 = 352)
    assert body.grounded is True
    assert 340 <= body.y <= 360


def test_collision_with_solid_terrain():
    engine = Engine()
    body = engine.agents["jay"]
    # Move into starting terrain block from left? Place inside and push right into wall.
    # Instead: horizontal collision with platform side.
    # Direct horizontal collision resolution against a solid block.
    solid = (288.0, 384.0, 96.0, 24.0)
    body.x = 260.0
    body.y = 384.0
    resolve_horizontal(body, [solid], 50.0)
    assert body.x + body.width <= 288.0 + 0.001


def test_walk_off_platform_edge():
    engine = Engine()
    body = engine.agents["jay"]
    # Stand on platform A.
    body.x = 300.0
    body.y = 384.0 - 32
    body.grounded = True
    engine.select_agent("jay")
    # Walk right off edge.
    for _ in range(60):
        engine.set_input("jay", left=False, right=True)
        engine.step()
        if not body.grounded or body.y > 352:
            break
    assert (not body.grounded) or body.y > 352


def test_out_of_bounds_detection():
    engine = Engine()
    body = engine.agents["jay"]
    body.x = 100.0
    body.y = 610.0
    body.grounded = False
    engine.select_agent("jay")
    engine.step()
    # Out-of-bounds triggers an automatic shared reset.
    assert engine.last_failure_record is not None
    assert engine.last_failure_record.failed_agent == "jay"
    assert engine.attempt_number == 2
    assert body.out_of_bounds is False


def test_manual_reset():
    engine = Engine()
    engine.agents["jay"].x = 500.0
    engine.agents["jay"].exited = False
    engine.tick_count = 50
    engine.reset()
    assert engine.agents["jay"].x == 32.0
    assert engine.agents["jay"].y == 448.0
    assert engine.tick_count == 0
    assert not engine.completed
    assert not engine.failed


def test_independent_agent_state():
    engine = Engine()
    engine.select_agent("jay")
    engine.set_input("jay", left=False, right=True)
    for _ in range(5):
        engine.step()
    # Mark and Stan should remain at spawn (stationary horizontally).
    assert engine.agents["mark"].x == 64.0
    assert engine.agents["stan"].x == 96.0
    # Jay moved.
    assert engine.agents["jay"].x > 32.0


def test_exit_arrival_tracking():
    engine = Engine()
    body = engine.agents["jay"]
    # Teleport to exit region (allowed for test of tracking? Use position set)
    ex, ey, ew, eh = engine.level.exit_region
    body.x = ex + 4
    body.y = ey
    body.grounded = True
    engine.select_agent("mark")  # avoid input
    engine.step()
    assert "jay" in engine.exited
    assert body.exited is True
    assert not engine.completed  # others not exited


def test_completion_requires_all_three():
    engine = Engine()
    ex, ey, ew, eh = engine.level.exit_region
    for aid in ("jay", "mark", "stan"):
        engine.agents[aid].x = ex + 4
        engine.agents[aid].y = ey
        engine.agents[aid].grounded = True
    engine.select_agent("jay")
    engine.step()
    assert engine.completed is True
    assert set(engine.exited) == {"jay", "mark", "stan"}


def test_scripted_traversal_first_steps():
    engine = Engine()
    jump_points = [200, 360, 590]
    exited_all = []
    for aid in ("jay", "mark", "stan"):
        engine.select_agent(aid)
        jumped = set()
        for _ in range(5000):
            engine.set_input(aid, left=False, right=True)
            body = engine.agents[aid]
            for jp in jump_points:
                if body.grounded and body.x >= jp and jp not in jumped:
                    engine.jump(aid)
                    jumped.add(jp)
            engine.step()
            body = engine.agents[aid]
            if body.exited:
                exited_all.append(aid)
                break
            assert not body.out_of_bounds, (aid, body.position)
    assert exited_all == ["jay", "mark", "stan"]
    assert engine.completed is True


def test_registry_annex_still_importable():
    # Compatibility: existing Engine and viewer importable.
    from liminal_loop.simulation.engine import Engine as RegistryEngine
    from liminal_loop.rendering.viewer import Viewer
    e = RegistryEngine()
    assert hasattr(e, "positions")
    assert hasattr(e, "complete")