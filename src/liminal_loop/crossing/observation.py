"""Structured observations for The Crossing."""

from .constants import (
    AGENT_HEIGHT,
    AGENT_WIDTH,
    GRAVITY,
    JUMP_VELOCITY,
    MAX_FALL_SPEED,
    MAX_JUMP_DISTANCE,
    MAX_WALK_DISTANCE,
    MOVE_SPEED,
)


def build_observation(engine, agent_id, last_outcome=None):
    body = engine.agents[agent_id]
    level = engine.level
    others = {}
    for aid, other in engine.agents.items():
        if aid == agent_id:
            continue
        others[aid] = {
            "position": [other.x, other.y],
            "velocity": [other.vx, other.vy],
            "grounded": other.grounded,
            "exited": other.exited,
            "out_of_bounds": other.out_of_bounds,
        }
    obs = {
        "agent": agent_id,
        "name": body.name,
        "position": [body.x, body.y],
        "velocity": [body.vx, body.vy],
        "grounded": body.grounded,
        "level": level.id,
        "level_name": level.name,
        "coordinate_system": "pixels; origin top-left; x increases right; y increases down",
        "body": {"width": body.width, "height": body.height},
        "limits": {
            "move_speed": MOVE_SPEED,
            "max_walk_distance": MAX_WALK_DISTANCE,
            "max_jump_distance": MAX_JUMP_DISTANCE,
            "min_action_distance": 1.0,
        },
        "jump_physics": {
            "gravity": GRAVITY,
            "jump_velocity": JUMP_VELOCITY,
            "max_fall_speed": MAX_FALL_SPEED,
        },
        "start_terrain": [list(r) for r in level.start_terrain],
        "platforms": [list(r) for r in level.platforms],
        "destination_terrain": [list(r) for r in level.destination_terrain],
        "pit": {"left": level.pit_bounds[0], "right": level.pit_bounds[1]},
        "exit_region": list(level.exit_region),
        "fall_boundary": level.fall_boundary,
        "agents": others,
    }
    if last_outcome is not None:
        obs["last_outcome"] = (last_outcome.to_dict() if hasattr(last_outcome, "to_dict")
                               else last_outcome)
    return obs