"""Structured actions, validation and execution for The Crossing."""

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .constants import (
    AGENT_HEIGHT,
    AGENT_WIDTH,
    MAX_FALL_SPEED,
    MOVE_SPEED,
)
from .level import Level
import json
import math
import re


# Centralized configurable limits.
MIN_ACTION_DISTANCE = 1.0
MAX_WALK_DISTANCE = 300.0
MAX_JUMP_DISTANCE = 300.0
IDLE_DURATION_TICKS = 30
MAX_ACTION_TICKS = 180
MAX_SPEECH_LENGTH = 400


def is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@dataclass
class ActionOutcome:
    agent: str
    action: Dict[str, Any]
    valid: bool
    status: str  # completed, rejected, timeout, timeout_airborne, failed_oob, exited
    start_position: Tuple[float, float]
    end_position: Tuple[float, float]
    requested_displacement: float
    actual_displacement: float
    ticks: int
    grounded: bool
    collision: bool
    exited: bool
    out_of_bounds: bool
    reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent": self.agent,
            "action": self.action,
            "valid": self.valid,
            "status": self.status,
            "start_position": [self.start_position[0], self.start_position[1]],
            "end_position": [self.end_position[0], self.end_position[1]],
            "requested_displacement": self.requested_displacement,
            "actual_displacement": self.actual_displacement,
            "ticks": self.ticks,
            "grounded": self.grounded,
            "collision": self.collision,
            "exited": self.exited,
            "out_of_bounds": self.out_of_bounds,
            "reason": self.reason,
        }


def validate_action(action: Any, agent_id: str, engine: Any) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Validate a structured action. Returns (ok, normalized_action, reason)."""
    if not isinstance(action, dict):
        return False, None, "action_must_be_object"
    action_type = action.get("action")
    if action_type not in ("walk", "jump", "idle"):
        return False, None, "unsupported_action"

    # Agent eligibility.
    if agent_id not in engine.agents:
        return False, None, "unknown_agent"
    body = engine.agents[agent_id]
    if body.exited:
        return False, None, "agent_already_exited"
    if body.out_of_bounds:
        return False, None, "agent_out_of_bounds"
    if not body.active:
        return False, None, "agent_inactive"
    if getattr(engine, "failed", False):
        return False, None, "scenario_failed"
    if getattr(engine, "completed", False):
        return False, None, "scenario_completed"

    if action_type == "idle":
        if not set(action.keys()).issubset({"action", "speech"}):
            return False, None, "unexpected_parameters"
        speech = None
        if "speech" in action:
            speech = action.get("speech")
            if not isinstance(speech, str) or len(speech) > MAX_SPEECH_LENGTH:
                return False, None, "invalid_speech"
        normalized = {"action": "idle"}
        if "speech" in action:
            normalized["speech"] = speech
        return True, normalized, None

    direction = action.get("direction")
    distance = action.get("distance")
    if not is_finite_number(distance):
        return False, None, "invalid_distance"
    distance = float(distance)

    if action_type == "walk":
        if not set(action.keys()).issubset({"action", "direction", "distance", "speech"}):
            return False, None, "unexpected_parameters"
        if direction not in ("left", "right"):
            return False, None, "invalid_direction"
        if abs(distance) < MIN_ACTION_DISTANCE or abs(distance) > MAX_WALK_DISTANCE:
            return False, None, "distance_out_of_range"
        speech = None
        if "speech" in action:
            speech = action.get("speech")
            if not isinstance(speech, str) or len(speech) > MAX_SPEECH_LENGTH:
                return False, None, "invalid_speech"
        # Distance sign follows direction; normalize magnitude.
        mag = abs(distance)
        normalized = {"action": "walk", "direction": direction, "distance": mag}
        if "speech" in action:
            normalized["speech"] = speech
        return True, normalized, None

    if action_type == "jump":
        if not set(action.keys()).issubset({"action", "direction", "distance", "speech"}):
            return False, None, "unexpected_parameters"
        if direction not in ("left", "right", "none"):
            return False, None, "invalid_direction"
        if abs(distance) > MAX_JUMP_DISTANCE:
            return False, None, "distance_out_of_range"
        if direction == "none" and distance != 0:
            return False, None, "invalid_direction_distance_combination"
        if not body.grounded:
            return False, None, "jump_requires_grounded"
        speech = None
        if "speech" in action:
            speech = action.get("speech")
            if not isinstance(speech, str) or len(speech) > MAX_SPEECH_LENGTH:
                return False, None, "invalid_speech"
        mag = abs(distance)
        normalized = {"action": "jump", "direction": direction, "distance": mag}
        if "speech" in action:
            normalized["speech"] = speech
        return True, normalized, None

    return False, None, "unsupported_action"


class ActionExecutor:
    """Executes a validated action through fixed-timestep physics."""

    def __init__(self, engine: Any, agent_id: str, action: Dict[str, Any]):
        self.engine = engine
        self.agent_id = agent_id
        self.action = action
        self.action_type = action["action"]
        self.start_position = (engine.agents[agent_id].x, engine.agents[agent_id].y)
        self.requested_signed = 0.0
        if self.action_type == "walk":
            self.requested_signed = (action["distance"] if action["direction"] == "right"
                                    else -action["distance"])
        elif self.action_type == "jump":
            if action["direction"] == "right":
                self.requested_signed = action["distance"]
            elif action["direction"] == "left":
                self.requested_signed = -action["distance"]
            else:
                self.requested_signed = 0.0
        self.ticks = 0
        self.max_ticks = MAX_ACTION_TICKS
        self.done = False
        self.status = "running"
        self.collision = False
        self.had_airborne = False
        self.reached = False
        self.idle_duration = IDLE_DURATION_TICKS
        self.outcome: Optional[ActionOutcome] = None

    def _finish(self, status: str, reason: Optional[str] = None) -> ActionOutcome:
        body = self.engine.agents[self.agent_id]
        actual = body.x - self.start_position[0]
        self.status = status
        self.done = True
        outcome = ActionOutcome(
            agent=self.agent_id,
            action=self.action,
            valid=True,
            status=status,
            start_position=self.start_position,
            end_position=(body.x, body.y),
            requested_displacement=self.requested_signed,
            actual_displacement=actual,
            ticks=self.ticks,
            grounded=body.grounded,
            collision=self.collision,
            exited=body.exited,
            out_of_bounds=body.out_of_bounds,
            reason=reason,
        )
        self.outcome = outcome
        return outcome

    def step(self) -> Optional[ActionOutcome]:
        if self.done:
            return self.outcome
        engine = self.engine
        body = engine.agents[self.agent_id]

        # Terminal states.
        if body.exited:
            return self._finish("exited")
        if body.out_of_bounds:
            return self._finish("failed_oob")

        # Timeout handling (explicit airborne handling).
        if self.ticks >= self.max_ticks:
            if not body.grounded and self.action_type in ("walk", "jump"):
                return self._finish("timeout_airborne", "execution_limit_reached_while_airborne")
            return self._finish("timeout", "execution_limit_reached")

        # Clear inputs for all agents; active agent sets its own.
        for aid in engine.agent_ids:
            engine.inputs[aid] = {"left": False, "right": False, "jump": False}
            engine.agents[aid].input_left = False
            engine.agents[aid].input_right = False
            engine.agents[aid].input_jump = False

        actual = body.x - self.start_position[0]

        if self.action_type == "walk":
            if abs(actual) < abs(self.requested_signed) - 0.5 and not self.reached:
                if self.requested_signed > 0:
                    engine.inputs[self.agent_id]["right"] = True
                    body.input_right = True
                else:
                    engine.inputs[self.agent_id]["left"] = True
                    body.input_left = True
            else:
                self.reached = True
                # If airborne, wait for landing without horizontal input.
                if body.grounded:
                    return self._finish("completed")
        elif self.action_type == "jump":
            if self.ticks == 0:
                if not body.grounded:
                    return self._finish("rejected_not_grounded", "jump_requires_grounded")
                body.jump_requested = True
                self.had_airborne = True
            # Maintain horizontal input during flight based on direction.
            if self.action.get("direction") in ("left", "right"):
                if self.action["direction"] == "right":
                    engine.inputs[self.agent_id]["right"] = True
                    body.input_right = True
                else:
                    engine.inputs[self.agent_id]["left"] = True
                    body.input_left = True
            # Detect landing.
            if self.ticks > 0 and body.grounded and self.had_airborne:
                # Ensure at least one airborne tick occurred.
                return self._finish("completed")
        elif self.action_type == "idle":
            if self.ticks >= self.idle_duration:
                return self._finish("completed")

        # Track collision: if body didn't move as expected horizontally.
        prev_x = body.x
        engine._action_in_progress = True
        try:
            engine.step()
        finally:
            engine._action_in_progress = False
        self.ticks += 1
        if abs(body.x - prev_x) < 0.001 and (
            (self.action_type == "walk" and not self.reached)
        ):
            # Blocked by solid.
            self.collision = True
            if body.grounded:
                # Walk blocked: resolve.
                if self.action_type == "walk":
                    self._finish("blocked")
                    return self.outcome

        # Post-step terminal states.
        if body.out_of_bounds:
            return self._finish("failed_oob")
        if body.exited:
            return self._finish("exited")

        # Jump landing detection after step.
        if self.action_type == "jump" and body.grounded and self.ticks > 0 and self.had_airborne:
            # Only finish if we were airborne; body.grounded after landing.
            # Heuristic: if vertical velocity is ~0 and tick > 0.
            return self._finish("completed")

        # Walk reached displacement and landed.
        if self.action_type == "walk" and self.reached and body.grounded:
            return self._finish("completed")

        return None

def _is_finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_crossing_action(action):
    if not isinstance(action, dict):
        return False
    action_type = action.get("action")
    if action_type not in ("walk", "jump", "idle"):
        return False
    if "speech" in action:
        speech = action.get("speech")
        if not isinstance(speech, str) or len(speech) > MAX_SPEECH_LENGTH:
            return False
    if action_type == "idle":
        if not set(action.keys()).issubset({"action", "speech"}):
            return False
        return True
    direction = action.get("direction")
    distance = action.get("distance")
    if not _is_finite_number(distance):
        return False
    if action_type == "walk":
        if not set(action.keys()).issubset({"action", "direction", "distance", "speech"}):
            return False
        if direction not in ("left", "right"):
            return False
        if abs(distance) < MIN_ACTION_DISTANCE or abs(distance) > MAX_WALK_DISTANCE:
            return False
        return True
    if action_type == "jump":
        if not set(action.keys()).issubset({"action", "direction", "distance", "speech"}):
            return False
        if direction not in ("left", "right", "none"):
            return False
        if abs(distance) > MAX_JUMP_DISTANCE:
            return False
        if direction == "none" and distance != 0:
            return False
        return True
    return False


def parse_crossing_action(content, secret="", wrapped=False):
    if not isinstance(content, str) or len(content) > 8192:
        raise ValueError("invalid content")
    text = content.strip()
    if text.startswith("```") and text.endswith("```") and len(text.splitlines()) >= 3:
        content = "\n".join(text.splitlines()[1:-1])
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate keys")
        return result
    try:
        action = json.loads(content, object_pairs_hook=unique_keys)
    except (ValueError, RecursionError):
        raise ValueError("invalid json")
    if wrapped and isinstance(action, dict) and set(action) == {"proposal"}:
        action = action["proposal"]
        if not isinstance(action, dict):
            raise ValueError("invalid proposal")
    elif wrapped:
        raise ValueError("invalid envelope")
    if not _valid_crossing_action(action):
        raise ValueError("invalid action")
    for value in (action.get("speech", ""),):
        if isinstance(value, str):
            if any((ord(c) < 32 and c not in "\n\t") or 0xd800 <= ord(c) <= 0xdfff for c in value):
                raise ValueError("invalid speech")
    decoded = json.dumps(action, ensure_ascii=False)
    if secret and secret in decoded:
        raise ValueError("credential leak")
    if re.search(r"authorization\s*:|bearer\s+\S+|gsk_[A-Za-z0-9]+", decoded, re.I):
        raise ValueError("credential leak")
    return action


# DecisionError-compatible alias for llm controller.
try:
    from ..simulation.controller import DecisionError
except Exception:
    class DecisionError(Exception):
        pass

def parse_action(content, secret="", wrapped=False):
    # Reuse crossing parser; raise DecisionError for compatibility with llm controller.
    try:
        return parse_crossing_action(content, secret, wrapped)
    except Exception as exc:
        raise DecisionError(str(exc))

parse_llm_action = parse_crossing_action
