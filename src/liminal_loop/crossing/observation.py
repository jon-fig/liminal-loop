"""Structured observations for The Crossing."""

from .constants import (
    COMMUNICATION_HISTORY_LIMIT,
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
    mem = None
    try:
        mem = engine.agent_memories.get(agent_id)
    except Exception:
        try:
            mem = engine.memory.get(agent_id)
        except Exception:
            mem = None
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
    obs["attempt"] = getattr(engine, "attempt_number", 1)
    obs["attempt_number"] = getattr(engine, "attempt_number", 1)
    obs["attempt_decisions"] = getattr(engine, "decisions_this_attempt", 0)
    obs["attempt_decision_count"] = getattr(engine, "decisions_this_attempt", 0)
    obs["previous_failures"] = getattr(engine, "failed_attempts", 0)
    obs["previous_failure_count"] = getattr(engine, "failed_attempts", 0)
    obs["failed_attempts"] = getattr(engine, "failed_attempts", 0)
    if mem is not None:
        obs["memory"] = {
            "recent_actions": list(getattr(mem, "recent_actions", [])),
            "significant_movements": list(getattr(mem, "significant_movements", [])),
            "shared_resets": list(getattr(mem, "shared_resets", [])),
        }
        obs["recent_personal_actions"] = list(getattr(mem, "recent_actions", []))
        obs["significant_movements"] = list(getattr(mem, "significant_movements", []))
        obs["recent_shared_resets"] = list(getattr(mem, "shared_resets", []))
    else:
        obs["memory"] = {"recent_actions": [], "significant_movements": [], "shared_resets": []}
        obs["recent_personal_actions"] = []
        obs["significant_movements"] = []
        obs["recent_shared_resets"] = []
    if last_outcome is not None:
        obs["last_outcome"] = (last_outcome.to_dict() if hasattr(last_outcome, "to_dict")
                               else last_outcome)
    try:
        conv = list(getattr(engine, "conversation", []) or [])
    except Exception:
        conv = []
    recent_comm = conv[-COMMUNICATION_HISTORY_LIMIT:]
    obs["recent_messages"] = recent_comm
    obs["communication"] = recent_comm
    obs["messages"] = recent_comm
    obs["conversation"] = recent_comm
    return obs