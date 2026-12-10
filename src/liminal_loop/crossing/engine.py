"""Simulation state for The Crossing scenario."""

from collections import deque
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .constants import (AGENT_COLORS, AGENT_NAMES, RESET_PRESENTATION_DELAY,
                        COMMUNICATION_HISTORY_LIMIT, MAX_MESSAGE_LENGTH,
                        MAX_SPEECH_LENGTH)
from .controller import OfflineController
from .level import Level, load_level, validate_level, list_levels
from .memory import (
    AgentMemory,
    FailureRecord,
    DETAILED_ATTEMPT_RECORDS,
    MEMORY_RECENT_PERSONAL_ACTIONS,
)
from .physics import AgentBody, reset_body, step_all
from .scheduler import CrossingScheduler

# Attempt status constants.
STATUS_IN_PROGRESS = "in_progress"
STATUS_FAILED = "failed"
STATUS_COMPLETED = "completed"
STATUS_RESTARTED = "restarted"


class Engine:
    """Crossing scenario engine (side-view platforming)."""

    def __init__(self, level: str = "first_steps", agents: Optional[List[str]] = None,
                 level_obj: Optional[Level] = None, presentation_delay: float = RESET_PRESENTATION_DELAY,
                 level_id: Optional[str] = None, progression: bool = False, campaign: bool = False,
                 participation: Optional[str] = None, participation_mode: Optional[str] = None,
                 mode: Optional[str] = None, overseer: bool = False):
        if participation is None:
            participation = participation_mode
        if participation is None:
            participation = mode
        if participation is None:
            participation = "spectator"
        self.scenario_name = "The Crossing"
        if level_id is not None:
            level = level_id
        if level_obj is not None:
            self.level = level_obj
        else:
            self.level = load_level(level)
        validate_level(self.level)
        self.level_id = self.level.id
        self.level_name = self.level.name
        self.participation_mode = participation or "spectator"
        if self.participation_mode not in ("spectator", "solo", "cooperative"):
            raise ValueError("Unsupported participation mode")
        if agents is None:
            if self.participation_mode == "solo":
                agents = ["overseer"]
            elif self.participation_mode == "cooperative":
                agents = ["overseer", "jay", "mark", "stan"]
            else:
                agents = ["jay", "mark", "stan"]
        if overseer and "overseer" not in agents:
            agents = ["overseer"] + list(agents)
        self.agent_ids = list(agents)
        # Overseer uses a distinct color/label.
        if "overseer" in self.agent_ids and "overseer" not in AGENT_COLORS:
            pass
        self.agents: Dict[str, AgentBody] = {}
        for aid in self.agent_ids:
            if aid == "overseer":
                body = AgentBody(id=aid, name="Overseer", color="#b7c6ff")
            else:
                body = AgentBody(
                    id=aid,
                    name=AGENT_NAMES.get(aid, aid.capitalize()),
                    color=AGENT_COLORS.get(aid, "#ffffff"),
                )
            self.agents[aid] = body

        # Validate overseer spawn for levels/modes that require it.
        if self.participation_mode in ("solo", "cooperative") and getattr(self.level, "overseer_spawn", None) is None:
            raise ValueError("Level does not support Overseer spawn")

        self.selected_agent = self.agent_ids[0] if self.agent_ids else None
        autonomous_ids = [aid for aid in self.agent_ids if aid != "overseer"]
        self.controllers = {aid: OfflineController() for aid in autonomous_ids}
        self.scheduler = CrossingScheduler(self)
        for aid in autonomous_ids:
            self.scheduler.set_controller(aid, self.controllers[aid])
        # Human decision tracking.
        self.human_decisions = 0
        self.autonomous_decisions = 0
        self.mechanism_events = []
        self.mechanism_events_this_attempt = []
        self.mechanism_state = {}
        self._init_mechanisms()
        self.last_outcomes = {aid: None for aid in self.agent_ids}
        self.last_outcome = None
        self.tick_count = 0
        self.dt = 1.0 / 60.0
        self.completed = False
        self.exited: set = set()
        self.out_of_bounds: set = set()
        self.failed = False
        self.inputs = {aid: {"left": False, "right": False, "jump": False} for aid in self.agent_ids}

        # Attempt / session lifecycle.
        self.presentation_delay = float(presentation_delay)
        self.headless = False
        self.reset_pending = False
        self._resetting = False
        self.reset_timer = 0.0
        self.termination_reason = None

        self.attempt_number = 1
        self.total_decisions = 0
        self.decisions_this_attempt = 0
        self.total_ticks = 0
        self.ticks_this_attempt = 0
        self.attempt_status = STATUS_IN_PROGRESS
        self.failed_attempts = 0
        self.completed_attempts = 0
        self.attempt_history: List[Dict[str, Any]] = []
        self.failure_records: List[FailureRecord] = []
        self.last_failure_record: Optional[FailureRecord] = None
        self._attempt_finalized = False
        self._pending_completion_finalization = False
        self._pending_completion_finalization = False

        # Persistent agent memory.
        autonomous_ids = [aid for aid in self.agent_ids if aid != "overseer"]
        self.agent_memories: Dict[str, AgentMemory] = {aid: AgentMemory() for aid in autonomous_ids}
        # Alias expected by some consumers.
        self.memory = self.agent_memories

        # Shared communication channel (bounded).
        self.conversation = deque(maxlen=COMMUNICATION_HISTORY_LIMIT)
        self.messages = self.conversation
        self.communication = self.conversation
        self.communication_limit = COMMUNICATION_HISTORY_LIMIT
        self.max_message_length = MAX_MESSAGE_LENGTH

        # Campaign / level progression state.
        self.progression_enabled = bool(progression or campaign)
        all_levels = [l.id for l in list_levels()]
        if self.participation_mode == "cooperative":
            self.campaign_levels = all_levels
        else:
            self.campaign_levels = [lid for lid in all_levels if lid != "common_ground"]
        try:
            self.campaign_index = self.campaign_levels.index(self.level_id)
        except ValueError:
            self.campaign_index = 0
        self.campaign_completed = False
        self.level_summaries = []
        self.current_level_summary = None
        self.previous_level_summary = None
        self.level_completion_summary = None
        self._level_summary_finalized = False
        self.human_decisions = 0
        self.autonomous_decisions = 0
        self.mechanism_events = []
        self.mechanism_events_this_attempt = []
        self.decisions_this_level = 0
        self.ticks_this_level = 0
        self.failed_attempts_this_level = 0
        self.completed_attempts_this_level = 0
        self.memory_archive = {aid: [] for aid in self.agent_ids if aid != "overseer"}
        self.request_budget = None
        self.token_budget = None
        self._last_observation_by_agent = {}

        self._restore_physical(initial=True)

    # Aliases for convenience / compatibility.
    @property
    def bodies(self):
        return self.agents

    @property
    def players(self):
        return self.agents

    @property
    def current_level(self):
        return self.level_id

    @property
    def attempt(self):
        return self.attempt_number

    @property
    def attempts(self):
        return self.attempt_number

    @property
    def ticks(self):
        return self.tick_count

    def _restore_physical(self, initial: bool = False) -> None:
        """Restore initial level state without lifecycle finalization."""
        self.exited = set()
        self.out_of_bounds = set()
        self.failed = False
        self.completed = False
        self.tick_count = 0
        self.ticks_this_attempt = 0
        self.decisions_this_attempt = 0
        self.last_outcomes = {aid: None for aid in self.agent_ids}
        self.last_outcome = None
        self.scheduler.reset()
        for aid in self.agent_ids:
            body = self.agents[aid]
            if aid == "overseer":
                spawn = getattr(self.level, "overseer_spawn", None) or self.level.spawns.get(aid)
            else:
                spawn = self.level.spawns[aid]
            reset_body(body, spawn)
            body.input_left = False
            body.input_right = False
            body.input_jump = False
            body.jump_requested = False
            self.inputs[aid] = {"left": False, "right": False, "jump": False}
        # Initial grounded support check.
        from .physics import on_ground
        solids = self._solids()
        for aid in self.agent_ids:
            body = self.agents[aid]
            if on_ground(body, solids):
                body.grounded = True
                body.vy = 0.0
                body.last_grounded_position = (body.x, body.y)
        self.scheduler.index = 0
        self._init_mechanisms()
        self.mechanism_events_this_attempt = []

    def reset(self) -> None:
        """Restart the current attempt while retaining session memory."""
        self.restart_attempt()

    def reset_level(self) -> None:
        self.restart_attempt()

    def restart_attempt(self) -> None:
        """Restart the current attempt (retain memory and session stats)."""
        if not self._attempt_finalized and self.attempt_status == STATUS_IN_PROGRESS:
            # Record as a manual restart of the in-progress attempt.
            self._finalize_attempt(STATUS_RESTARTED, manual=True)
        ended_attempt = self.attempt_number
        self._restore_physical()
        self.attempt_number += 1
        self.attempt_status = STATUS_IN_PROGRESS
        self._attempt_finalized = False
        self._pending_completion_finalization = False
        self.reset_pending = False
        self.reset_timer = 0.0
        try:
            self.add_message("system", f"Attempt {ended_attempt} restarted manually. "
                                      f"All participants have returned to their starting positions.",
                             attempt=ended_attempt, kind="manual_reset")
        except Exception:
            pass
        self.reset_timer = 0.0
        self.scheduler.index = 0

    # Aliases for manual attempt restart.
    reset_attempt = restart_attempt
    restart_current_attempt = restart_attempt

    def reset_session(self) -> None:
        """Start an entirely new session, clearing memory and stats."""
        self.new_session()

    def new_session(self) -> None:
        # Rebuild memory only for autonomous participants.  The human-controlled
        # Overseer intentionally has no autonomous agent memory, even after a
        # full session reset.
        self.agent_memories = {
            aid: AgentMemory() for aid in self.agent_ids if aid != "overseer"
        }
        self.memory = self.agent_memories
        self.attempt_history = []
        self.failure_records = []
        self.level_summaries = []
        self.current_level_summary = None
        self.previous_level_summary = None
        self.level_completion_summary = None
        self._level_summary_finalized = False
        self.campaign_completed = False
        self.decisions_this_level = 0
        self.ticks_this_level = 0
        self.failed_attempts_this_level = 0
        self.completed_attempts_this_level = 0

        try:
            self.conversation.clear()
        except Exception:
            self.conversation = deque(maxlen=COMMUNICATION_HISTORY_LIMIT)
            self.messages = self.conversation
            self.communication = self.conversation
        self.last_failure_record = None
        self.total_decisions = 0
        self.total_ticks = 0
        self.failed_attempts = 0
        self.completed_attempts = 0
        self.termination_reason = None
        self.attempt_number = 1
        self._attempt_finalized = False
        self._pending_completion_finalization = False
        self.attempt_status = STATUS_IN_PROGRESS
        self._restore_physical()
        self.scheduler.reset()
        self.scheduler.index = 0
        self.reset_pending = False
        self.reset_timer = 0.0

    # Aliases for full session reset.
    reset_all = new_session
    clear_session = new_session
    reset_everything = new_session

    def _finalize_attempt(self, status: str, failed_agent: Optional[str] = None,
                          failure_record: Optional[FailureRecord] = None,
                          manual: bool = False) -> None:
        if self._attempt_finalized:
            return
        self._attempt_finalized = True
        summary = {
            "attempt": self.attempt_number,
            "level": self.level_id,
            "status": status,
            "manual": manual,
            "decisions": self.decisions_this_attempt,
            "ticks": self.ticks_this_attempt,
            "failed_agent": failed_agent,
        }
        if failure_record is not None:
            summary["failure_record"] = (failure_record.to_dict()
                                         if hasattr(failure_record, "to_dict") else failure_record)
        self.attempt_history.append(summary)
        if len(self.attempt_history) > DETAILED_ATTEMPT_RECORDS:
            self.attempt_history.pop(0)
        if status == STATUS_FAILED:
            self.failed_attempts += 1
            self.failed_attempts_this_level += 1
        elif status == STATUS_COMPLETED:
            self.completed_attempts += 1
            self.completed_attempts_this_level += 1
        self.attempt_status = status
        # Generate level completion summary on completion.
        if status == STATUS_COMPLETED and not self._level_summary_finalized:
            self._finalize_level_completion()

    def _llm_aggregate(self):
        controllers = getattr(self.scheduler, "controllers", {}) or {}
        reqs = succ = failed = retries = 0
        inp = out = total = 0
        latencies = []
        per_agent = {}
        for aid, c in controllers.items():
            d = c.diagnostics() if hasattr(c, "diagnostics") else {}
            per_agent[aid] = d
            reqs += int(d.get("requests", 0) or 0)
            succ += int(d.get("successful", 0) or 0)
            failed += int(d.get("failed", 0) or 0)
            inp += int(d.get("input_tokens", 0) or 0)
            out += int(d.get("output_tokens", 0) or 0)
            total += int(d.get("total_tokens", 0) or 0)
            if d.get("latency") is not None:
                latencies.append(d.get("latency"))
        mode = "llm" if any("LLM" in type(c).__name__ or "CrossingLLM" in type(c).__name__ for c in controllers.values()) else "offline"
        return {
            "requests": reqs,
            "successful": succ,
            "failed": failed,
            "input_tokens": (inp if reqs > 0 else None),
            "output_tokens": (out if reqs > 0 else None),
            "total_tokens": (total if reqs > 0 else None),
            "average_latency": (sum(latencies) / len(latencies) if latencies else None),
            "controller_mode": mode,
            "per_agent": per_agent,
        }

    def _finalize_level_completion(self):
        if self._level_summary_finalized:
            return
        self._level_summary_finalized = True
        agg = self._llm_aggregate()
        total_attempts = self.failed_attempts_this_level + self.completed_attempts_this_level
        if total_attempts == 0:
            total_attempts = self.attempt_number - 1 if self.attempt_number > 1 else 1
        summary = {
            "participation_mode": self.participation_mode,
            "required_participants": len(self.agent_ids),
            "human_decisions": self.human_decisions,
            "autonomous_decisions": self.autonomous_decisions,
            "mechanism_activation_events": len(self.mechanism_events_this_attempt),
            "level": self.level_id,
            "level_id": self.level_id,
            "level_name": self.level_name,
            "name": self.level_name,
            "total_attempts": total_attempts,
            "failed_attempts": self.failed_attempts_this_level,
            "total_decisions": self.decisions_this_level,
            "current_level_decisions": self.decisions_this_level,
            "physics_ticks": self.ticks_this_level,
            "simulated_elapsed_seconds": self.ticks_this_level / 60.0,
            "simulated_time_seconds": self.ticks_this_level / 60.0,
            "completion_status": {aid: (aid in self.exited or getattr(self.agents[aid], "exited", False)) for aid in self.agent_ids},
            "agents_exited": sorted(self.exited),
            "provider_request_count": agg["requests"],
            "requests": agg["requests"],
            "input_tokens": agg["input_tokens"],
            "output_tokens": agg["output_tokens"],
            "total_tokens": agg["total_tokens"],
            "reported_tokens": agg["total_tokens"],
            "average_request_latency": agg["average_latency"],
            "controller_mode": agg["controller_mode"],
        }
        if self.progression_enabled:
            summary["campaign"] = {
                "levels_completed": len(self.level_summaries) + 1,
                "total_decisions": self.total_decisions,
                "total_ticks": self.total_ticks,
                "failed_attempts": self.failed_attempts,
                "completed_levels": [s.get("level") for s in self.level_summaries] + [self.level_id],
            }
        self.current_level_summary = summary
        self.level_completion_summary = summary
        self.level_summaries.append(summary)
        self.previous_level_summary = summary

    def change_level(self, level_id, reset_attempt=True, archive_memory=True, cancel_pending=True,
                    invalidate_pending=True, clear_actions=True):
        if cancel_pending:
            try:
                self.scheduler.cancel_pending()
            except Exception:
                pass
        if invalidate_pending:
            try:
                self.scheduler.discard = True
            except Exception:
                pass
        if clear_actions:
            try:
                self.scheduler.active_executor = None
                self.scheduler.active_agent = None
                self.scheduler.current_action = None
                self.scheduler.index = 0
            except Exception:
                pass
            for aid in self.agent_ids:
                try:
                    self.inputs[aid] = {"left": False, "right": False, "jump": False}
                    body = self.agents[aid]
                    body.input_left = False
                    body.input_right = False
                    body.input_jump = False
                    body.jump_requested = False
                except Exception:
                    pass
        if archive_memory:
            for aid, mem in self.agent_memories.items():
                try:
                    self.memory_archive.setdefault(aid, []).append({
                        "level": self.level_id,
                        "level_id": self.level_id,
                        "recent_actions": [dict(x) if isinstance(x, dict) else x for x in list(mem.recent_actions)],
                        "significant_movements": [dict(x) if isinstance(x, dict) else x for x in list(mem.significant_movements)],
                        "shared_resets": [dict(x) if isinstance(x, dict) else x for x in list(mem.shared_resets)],
                    })
                except Exception:
                    pass
        # Clear geometry-specific movement memories for the new level.
        for mem in self.agent_memories.values():
            try:
                mem.recent_actions.clear()
            except Exception:
                pass
            try:
                mem.significant_movements.clear()
            except Exception:
                pass
            try:
                mem.shared_resets.clear()
            except Exception:
                pass
        # Load new level.
        new_level = load_level(level_id)
        validate_level(new_level)
        self.level = new_level
        self.level_id = new_level.id
        self.level_name = new_level.name
        try:
            self.campaign_index = self.campaign_levels.index(self.level_id)
        except ValueError:
            pass
        self._level_summary_finalized = False
        # Reset stale outcomes.
        self.last_outcomes = {aid: None for aid in self.agent_ids}
        self.last_outcome = None
        self.scheduler.last_outcomes = self.last_outcomes
        self.scheduler.last_outcome = None
        self.reset_pending = False
        self.reset_timer = 0.0
        self._restore_physical()
        try:
            self.scheduler._sync_stats()
        except Exception:
            pass
        if reset_attempt:
            self.attempt_number = 1
            self.decisions_this_attempt = 0
            self.ticks_this_attempt = 0
            self.ticks_this_level = 0
            self.decisions_this_level = 0
            self.failed_attempts_this_level = 0
            self.completed_attempts_this_level = 0
            self.attempt_status = STATUS_IN_PROGRESS
            self._attempt_finalized = False
        self._pending_completion_finalization = False
        self.mechanism_events_this_attempt = []
        self._init_mechanisms()
        self.scheduler.index = 0
        return self.level

    # Aliases for level selection.
    set_level = change_level
    switch_level = change_level
    select_level = change_level
    start_level = change_level
    load_level = change_level

    def advance_level(self):
        if not self.completed or self.campaign_completed:
            return False
        if self.campaign_index >= len(self.campaign_levels) - 1:
            self.campaign_completed = True
            # Campaign summary.
            self.campaign_summary = {
                "completed": True,
                "levels": [s.get("level") for s in self.level_summaries],
                "total_decisions": self.total_decisions,
                "total_ticks": self.total_ticks,
                "failed_attempts": self.failed_attempts,
                "level_summaries": list(self.level_summaries),
            }
            return False
        self.campaign_index += 1
        next_id = self.campaign_levels[self.campaign_index]
        self.change_level(next_id, reset_attempt=True, archive_memory=True)
        return True

    def advance_campaign(self):
        return self.advance_level()

    def next_level(self):
        return self.advance_level()

    def inspect_agent(self, agent_id=None):
        if agent_id is None:
            agent_id = self.selected_agent
        if agent_id not in self.agents:
            return {}
        body = self.agents[agent_id]
        mem = self.agent_memories.get(agent_id)
        controllers = getattr(self.scheduler, "controllers", {}) or {}
        c = controllers.get(agent_id)
        diag = c.diagnostics() if hasattr(c, "diagnostics") else {}
        last_obs = getattr(self.scheduler, "last_observations", {}).get(agent_id)
        last_req = getattr(self.scheduler, "last_requested_actions", {}).get(agent_id)
        last_acc = getattr(self.scheduler, "last_accepted_actions", {}).get(agent_id)
        last_out = self.last_outcomes.get(agent_id)
        return {
            "agent": agent_id,
            "identity": agent_id,
            "controller_mode": ("llm" if "LLM" in type(c).__name__ or "CrossingLLM" in type(c).__name__ else "offline") if c is not None else "unknown",
            "controller": type(c).__name__ if c is not None else None,
            "provider": diag.get("provider"),
            "model": diag.get("model"),
            "position": [body.x, body.y],
            "velocity": [body.vx, body.vy],
            "grounded": body.grounded,
            "exited": body.exited,
            "out_of_bounds": body.out_of_bounds,
            "latest_observation": last_obs,
            "latest_requested_action": last_req,
            "latest_accepted_action": last_acc,
            "latest_outcome": (last_out.to_dict() if hasattr(last_out, "to_dict") else last_out),
            "recent_personal_actions": list(mem.recent_actions) if mem is not None else [],
            "significant_movements": list(mem.significant_movements) if mem is not None else [],
            "shared_resets": list(mem.shared_resets) if mem is not None else [],
            "request_state": getattr(self.scheduler, "pending_agent", None),
            "pending": getattr(self.scheduler, "pending", None) is not None,
            "latest_latency": diag.get("latency"),
            "request_count": diag.get("requests", 0),
            "successful_requests": diag.get("successful", 0),
            "failed_requests": diag.get("failed", 0),
            "retry_count": diag.get("retries", 0),
            "input_tokens": diag.get("input_tokens", 0),
            "output_tokens": diag.get("output_tokens", 0),
            "total_tokens": diag.get("total_tokens", 0),
            "estimated_usage": diag.get("total_tokens", 0),
            "latest_error": (diag.get("errors") or [None])[-1],
            "provider_errors": diag.get("provider_errors", 0),
        }

    inspect = inspect_agent
    developer_inspector = inspect_agent
    inspector = inspect_agent

    def geometry_debug_data(self):
        return {
            "agents": [{"id": aid, "rect": list(self.agents[aid].rect), "position": [self.agents[aid].x, self.agents[aid].y]} for aid in self.agent_ids],
            "solids": [list(r) for r in self.level.solids],
            "platforms": [list(r) for r in self.level.platforms],
            "start_terrain": [list(r) for r in self.level.start_terrain],
            "destination_terrain": [list(r) for r in self.level.destination_terrain],
            "exit_region": list(self.level.exit_region),
            "fall_boundary": self.level.fall_boundary,
            "world_width": self.level.world_width,
            "world_height": self.level.world_height,
        }

    geometry_diagnostics = geometry_debug_data
    debug_geometry = geometry_debug_data

    def prompt_size_report(self, observation=None, settings=None):
        from .llm_controller import measure_prompt_size
        if observation is None:
            from .observation import build_observation
            aid = self.selected_agent or self.agent_ids[0]
            observation = build_observation(self, aid)
        return measure_prompt_size(observation, settings)


    def _init_mechanisms(self) -> None:
        level = self.level
        self.mechanism_state = {
            "pressure_plates": {m.get("id"): False for m in getattr(level, "pressure_plates", []) or []},
            "doors": {m.get("id"): "closed" for m in getattr(level, "doors", []) or []},
            "releases": {m.get("id"): False for m in getattr(level, "release_mechanisms", []) or []},
            "latched": {m.get("id"): False for m in getattr(level, "doors", []) or []},
        }

    def _solids(self):
        solids = [list(r) for r in self.level.solids]
        for door in getattr(self.level, "doors", []) or []:
            if not self._door_open(door.get("id")):
                solids.append(list(door.get("rect")))
        return solids

    def _door_open(self, door_id):
        if door_id is None:
            return True
        state = self.mechanism_state.get("doors", {}).get(door_id, "closed")
        return state == "open"

    def _mechanism_occupants(self, rect):
        occ = []
        for aid in self.agent_ids:
            body = self.agents[aid]
            if body.exited or body.out_of_bounds:
                continue
            bx, by, bw, bh = body.rect
            rx, ry, rw, rh = rect
            if bx < rx + rw and bx + bw > rx and by < ry + rh and by + bh > ry:
                occ.append(aid)
        return occ

    def _update_mechanisms(self):
        level = self.level
        plates = getattr(level, "pressure_plates", []) or []
        doors = getattr(level, "doors", []) or []
        releases = getattr(level, "release_mechanisms", []) or []
        # Pressure plates.
        for plate in plates:
            pid = plate.get("id")
            rect = plate.get("rect")
            occ = self._mechanism_occupants(rect)
            active = len(occ) > 0
            prev = self.mechanism_state["pressure_plates"].get(pid, False)
            if active != prev:
                self.mechanism_events.append({"type": "pressure_plate", "id": pid, "active": active, "occupants": occ})
                self.mechanism_events_this_attempt.append(self.mechanism_events[-1])
            self.mechanism_state["pressure_plates"][pid] = active
            # store occupants
            self.mechanism_state.setdefault("plate_occupants", {})[pid] = occ
        # Release mechanisms.
        for rel in releases:
            rid = rel.get("id")
            rect = rel.get("rect")
            occ = self._mechanism_occupants(rect)
            active = len(occ) > 0
            prev = self.mechanism_state["releases"].get(rid, False)
            if active and not prev:
                self.mechanism_events.append({"type": "release", "id": rid, "activator": occ})
                self.mechanism_events_this_attempt.append(self.mechanism_events[-1])
                # latch controlled doors
                for door in doors:
                    if door.get("release") == rid:
                        self.mechanism_state["latched"][door.get("id")] = True
            self.mechanism_state["releases"][rid] = active or prev
        # Doors.
        for door in doors:
            did = door.get("id")
            plate_id = door.get("controlled_by")
            plate_active = self.mechanism_state["pressure_plates"].get(plate_id, False) if plate_id else False
            latched = self.mechanism_state["latched"].get(did, False)
            new_state = "open" if (plate_active or latched) else "closed"
            prev_state = self.mechanism_state["doors"].get(did, "closed")
            if new_state == "closed" and prev_state == "open":
                if self._mechanism_occupants(door.get("rect")):
                    new_state = "open"
            if new_state != prev_state:
                self.mechanism_events.append({"type": "door", "id": did, "state": new_state})
                self.mechanism_events_this_attempt.append(self.mechanism_events[-1])
            self.mechanism_state["doors"][did] = new_state

    @property
    def human_participant(self):
        if self.participation_mode in ("solo", "cooperative"):
            return "overseer"
        return None

    def submit_human_action(self, action):
        sched = self.scheduler
        if not getattr(sched, "waiting_for_human", False):
            return False
        aid = getattr(sched, "human_turn_agent", None) or self.human_participant
        obs = None
        try:
            from .observation import build_observation
            obs = build_observation(self, aid, sched.last_outcomes.get(aid))
        except Exception:
            obs = None
        res = sched._validate_and_prepare(aid, action, obs) if obs is not None else None
        if res is None:
            return False
        sched.waiting_for_human = False
        sched.human_turn_agent = None
        if res[0] == "rejected":
            pass
        if aid == "overseer":
            self.human_decisions += 1
        else:
            self.autonomous_decisions += 1
        return res

    def pass_human_turn(self):
        return self.submit_human_action({"action": "idle"})

    def supported_participation_modes_for_level(self, level_id=None):
        lvl = self.level if level_id is None else load_level(level_id)
        return list(getattr(lvl, "supported_participation_modes", None) or getattr(lvl, "participation_modes", []) or [])

    def trigger_shared_reset(self, failed_agent: str, outcome: Any = None,
                             decision_number: Optional[int] = None,
                             reason: str = "out_of_bounds") -> bool:
        if self._resetting or self.reset_pending:
            return False
        self._resetting = True
        try:
            body = self.agents[failed_agent]
            other_progress = {}
            for aid, b in self.agents.items():
                if aid == failed_agent:
                    continue
                other_progress[aid] = {
                    "position": [b.x, b.y],
                    "exited": b.exited,
                    "out_of_bounds": b.out_of_bounds,
                    "grounded": b.grounded,
                }
            reached = [aid for aid in self.agent_ids
                       if (aid in self.exited) or self.agents[aid].exited]
            last_grounded = getattr(body, "last_grounded_position", None)
            last_grounded_list = (list(last_grounded) if last_grounded is not None else None)
            fr = FailureRecord(
                attempt_number=self.attempt_number,
                level_id=self.level_id,
                failed_agent=failed_agent,
                decision_number=(decision_number if decision_number is not None
                                 else self.total_decisions),
                requested_action=(outcome.action if (outcome is not None and hasattr(outcome, "action"))
                                  else (outcome.get("action") if isinstance(outcome, dict) else None)),
                starting_position=list(outcome.start_position) if (outcome is not None and hasattr(outcome, "start_position")) else [body.x, body.y],
                last_grounded_position=last_grounded_list,
                final_position=list(outcome.end_position) if (outcome is not None and hasattr(outcome, "end_position")) else [body.x, body.y],
                requested_displacement=(outcome.requested_displacement if (outcome is not None and hasattr(outcome, "requested_displacement")) else 0.0),
                actual_displacement=(outcome.actual_displacement if (outcome is not None and hasattr(outcome, "actual_displacement")) else 0.0),
                terrain_geometry=[list(r) for r in self.level.solids],
                failure_reason=reason,
                other_agents=other_progress,
                agents_reached_exit=reached,
                ticks=(outcome.ticks if (outcome is not None and hasattr(outcome, "ticks")) else None),
            )

            # Finalize the failed attempt.
            self._finalize_attempt(STATUS_FAILED, failed_agent=failed_agent, failure_record=fr)

            # Update persistent memories.
            shared_summary = {
                "attempt": fr.attempt_number,
                "level": fr.level_id,
                "triggered_by": failed_agent,
                "reason": reason,
                "decision": fr.decision_number,
                "failed_action": fr.requested_action,
                "failed_start": fr.starting_position,
                "failed_final": fr.final_position,
                "requested_displacement": fr.requested_displacement,
                "actual_displacement": fr.actual_displacement,
                "other_agents": fr.other_agents,
                "agents_reached_exit": fr.agents_reached_exit,
            }
            for aid in self.agent_ids:
                if aid == "overseer":
                    continue
                mem = self.agent_memories.get(aid)
                if mem is not None:
                    mem.shared_resets.append(shared_summary)
            failed_mem = self.agent_memories.get(failed_agent)
            if failed_mem is not None and failed_agent != "overseer":
                failed_mem.significant_movements.append({
                    "type": "reset_triggered",
                    "attempt": fr.attempt_number,
                    "decision": fr.decision_number,
                    "action": fr.requested_action,
                    "start": fr.starting_position,
                    "final": fr.final_position,
                    "requested": fr.requested_displacement,
                    "actual": fr.actual_displacement,
                    "reason": reason,
                })

            self.last_failure_record = fr
            self.failure_records.append(fr)
            if len(self.failure_records) > DETAILED_ATTEMPT_RECORDS:
                self.failure_records.pop(0)

            # Shared system event for the reset (communication persists across resets).
            try:
                name = AGENT_NAMES.get(failed_agent, failed_agent)
            except Exception:
                name = failed_agent
            system_text = (f"Attempt {fr.attempt_number} ended when {name} fell out of bounds. "
                           f"All participants have returned to their starting positions.")
            self.add_message("system", system_text, attempt=fr.attempt_number,
                             decision=fr.decision_number, kind="reset")

            # Restore physical state.
            self._restore_physical()
            self.attempt_number += 1
            self.attempt_status = STATUS_IN_PROGRESS
            self._attempt_finalized = False

            if self.headless:
                self.reset_pending = False
                self.reset_timer = 0.0
            else:
                self.reset_pending = True
                self.reset_timer = self.presentation_delay
            return True
        finally:
            self._resetting = False

    def add_message(self, sender, text, recipient=None, attempt=None, decision=None,
                    tick=None, kind=None, **kwargs):
        if text is None:
            return None
        text = str(text).strip()
        if not text:
            return None
        if len(text) > self.max_message_length:
            text = text[:self.max_message_length]
        msg = {
            "sender": sender,
            "text": text,
            "content": text,
            "message": text,
            "recipient": recipient,
            "attempt": (attempt if attempt is not None else self.attempt_number),
            "decision": (decision if decision is not None else self.total_decisions),
            "tick": (tick if tick is not None else self.tick_count),
            "kind": kind or "speech",
        }
        msg.update(kwargs)
        self.conversation.append(msg)
        return msg

    # Aliases for communication.
    add_communication_message = add_message
    record_message = add_message
    send_message = add_message
    post_message = add_message

    def send_overseer_message(self, text, recipient=None, **kwargs):
        return self.add_message("overseer", text, recipient=recipient, kind="overseer", **kwargs)

    # Aliases.
    overseer_message = send_overseer_message
    add_overseer_message = send_overseer_message
    submit_overseer_message = send_overseer_message

    def select_agent(self, agent_id: str) -> None:
        if agent_id in self.agents:
            self.selected_agent = agent_id

    def set_input(self, agent_id: Optional[str] = None, left: Optional[bool] = None,
                  right: Optional[bool] = None, jump: Optional[bool] = None) -> None:
        if agent_id is None:
            agent_id = self.selected_agent
        if agent_id not in self.agents:
            return
        st = self.inputs[agent_id]
        if left is not None:
            st["left"] = bool(left)
        if right is not None:
            st["right"] = bool(right)
        if jump is not None:
            st["jump"] = bool(jump)
        body = self.agents[agent_id]
        body.input_left = st["left"]
        body.input_right = st["right"]
        body.input_jump = st["jump"]

    def move_selected(self, direction: int) -> None:
        if self.selected_agent is None:
            return
        if direction < 0:
            self.set_input(self.selected_agent, left=True, right=False)
        elif direction > 0:
            self.set_input(self.selected_agent, left=False, right=True)
        else:
            self.set_input(self.selected_agent, left=False, right=False)

    def clear_input(self, agent_id: Optional[str] = None) -> None:
        if agent_id is None:
            agent_id = self.selected_agent
        if agent_id in self.agents:
            self.set_input(agent_id, left=False, right=False, jump=False)

    def jump(self, agent_id: Optional[str] = None) -> None:
        if agent_id is None:
            agent_id = self.selected_agent
        if agent_id not in self.agents:
            return
        body = self.agents[agent_id]
        if body.grounded and body.active and not body.exited:
            body.jump_requested = True

    def jump_selected(self) -> None:
        self.jump(self.selected_agent)

    def step(self, dt: Optional[float] = None, active_agent: Optional[str] = None) -> None:
        if dt is None:
            dt = self.dt
        # Sync input state to bodies.
        for aid in self.agent_ids:
            st = self.inputs[aid]
            body = self.agents[aid]
            body.input_left = bool(st.get("left", False))
            body.input_right = bool(st.get("right", False))
            if st.get("jump"):
                if body.grounded:
                    body.jump_requested = True
                st["jump"] = False
                body.input_jump = False

        step_all(list(self.agents.values()), self.level, dt, solids=self._solids())
        try:
            self._update_mechanisms()
        except Exception:
            pass
        self.tick_count += 1
        self.ticks_this_attempt += 1
        self.total_ticks += 1
        self.ticks_this_level += 1

        # Exit / OOB detection.
        newly_oob = []
        for aid in self.agent_ids:
            body = self.agents[aid]
            if body.exited:
                continue
            if body.out_of_bounds:
                if aid not in self.out_of_bounds:
                    self.out_of_bounds.add(aid)
                    newly_oob.append(aid)
                self.failed = True
                continue
            # Intersection with exit region.
            bx, by, bw, bh = body.rect
            ex, ey, ew, eh = self.level.exit_region
            if bx < ex + ew and bx + bw > ex and by < ey + eh and by + bh > ey:
                body.exited = True
                body.active = False
                self.exited.add(aid)

        if len(self.exited) == len(self.agent_ids):
            self.completed = True
            if not self._attempt_finalized:
                # Defer finalization until the scheduler has recorded this decision.
                self._pending_completion_finalization = True

        # Automatic shared reset when no action is in progress (e.g. manual mode).
        if newly_oob and not self.reset_pending and not self._resetting:
            if (not getattr(self, "_action_in_progress", False)
                    and getattr(self.scheduler, "active_executor", None) is None):
                aid = newly_oob[0]
                self.trigger_shared_reset(aid, None, decision_number=self.total_decisions,
                                         reason="out_of_bounds")

    # Aliases.
    def tick(self, dt: Optional[float] = None) -> None:
        self.step(dt)

    def update(self, dt: Optional[float] = None) -> None:
        self.step(dt)

    def step_many(self, n: int, dt: Optional[float] = None) -> None:
        for _ in range(n):
            self.step(dt)

    @property
    def complete(self) -> bool:
        return self.completed

    def is_complete(self) -> bool:
        return self.completed

    def all_exited(self) -> bool:
        return len(self.exited) == len(self.agent_ids)

    def status(self) -> dict:
        status = {
            "scenario": self.scenario_name,
            "level": self.level_name,
            "level_id": self.level_id,
            "tick": self.tick_count,
            "ticks_this_attempt": self.ticks_this_attempt,
            "total_ticks": self.total_ticks,
            "selected": self.selected_agent,
            "exited": sorted(self.exited),
            "out_of_bounds": sorted(self.out_of_bounds),
            "completed": self.completed,
            "attempt": self.attempt_number,
            "attempt_number": self.attempt_number,
            "attempt_status": self.attempt_status,
            "decisions_this_attempt": self.decisions_this_attempt,
            "total_decisions": self.total_decisions,
            "failed_attempts": self.failed_attempts,
            "completed_attempts": self.completed_attempts,
            "reset_pending": self.reset_pending,
            "termination_reason": self.termination_reason,
            "agents": {
                aid: {
                    "position": self.agents[aid].position,
                    "velocity": self.agents[aid].velocity,
                    "grounded": self.agents[aid].grounded,
                    "exited": self.agents[aid].exited,
                    "out_of_bounds": self.agents[aid].out_of_bounds,
                }
                for aid in self.agent_ids
            },
        }
        status["scheduler"] = {
            "running": self.scheduler.running,
            "paused": self.scheduler.paused,
            "decision_count": self.scheduler.decision_count,
            "current_agent": self.scheduler.active_agent,
            "current_action": self.scheduler.current_action,
        }
        if self.last_outcome is not None:
            status["last_outcome"] = (self.last_outcome.to_dict()
                                     if hasattr(self.last_outcome, "to_dict") else self.last_outcome)
        if self.last_failure_record is not None:
            status["last_failure"] = self.last_failure_record.to_dict()
            status["most_recent_failure"] = self.last_failure_record.to_dict()
        status["memory"] = {
            aid: {
                "recent_actions": len(self.agent_memories.get(aid, AgentMemory()).recent_actions) if aid in self.agent_memories else 0,
                "significant_movements": len(self.agent_memories.get(aid, AgentMemory()).significant_movements) if aid in self.agent_memories else 0,
                "shared_resets": len(self.agent_memories.get(aid, AgentMemory()).shared_resets) if aid in self.agent_memories else 0,
            }
            for aid in self.agent_ids
        }
        status["communication"] = list(self.conversation)
        status["recent_messages"] = list(self.conversation)
        status["current_level_decisions"] = self.decisions_this_level
        status["level_decisions"] = self.decisions_this_level
        status["current_level_ticks"] = self.ticks_this_level
        status["level_ticks"] = self.ticks_this_level
        status["failed_attempts_this_level"] = self.failed_attempts_this_level
        status["completed_attempts_this_level"] = self.completed_attempts_this_level
        status["cumulative_decisions"] = self.total_decisions
        status["cumulative_ticks"] = self.total_ticks
        status["cumulative_failed_attempts"] = self.failed_attempts
        status["campaign_completed"] = self.campaign_completed
        status["participation_mode"] = self.participation_mode
        status["human_participant"] = self.human_participant
        status["waiting_for_human"] = getattr(self.scheduler, "waiting_for_human", False)
        status["human_turn"] = getattr(self.scheduler, "human_turn_agent", None)
        status["mechanism_state"] = getattr(self, "mechanism_state", {})
        status["mechanism_events"] = len(getattr(self, "mechanism_events_this_attempt", []))
        status["level_summaries"] = list(self.level_summaries)
        status["level_completion_summary"] = self.level_completion_summary
        status["current_level_summary"] = self.current_level_summary
        if hasattr(self, "campaign_summary"):
            status["campaign_summary"] = self.campaign_summary

        # LLM/token accounting (best-effort).
        try:
            controllers = getattr(self.scheduler, "controllers", {}) or {}
            reqs = succ = failed = retries = 0
            inp = out = total = 0
            per_agent = {}
            latencies = []
            for aid, c in controllers.items():
                d = c.diagnostics() if hasattr(c, "diagnostics") else {}
                per_agent[aid] = d
                reqs += int(d.get("requests", 0) or 0)
                succ += int(d.get("successful", 0) or 0)
                failed += int(d.get("failed", 0) or 0)
                inp += int(d.get("input_tokens", 0) or 0)
                out += int(d.get("output_tokens", 0) or 0)
                total += int(d.get("total_tokens", 0) or 0)
                if d.get("latency") is not None:
                    latencies.append(d.get("latency"))
            status["llm"] = {
                "requests": reqs,
                "successful": succ,
                "failed": failed,
                "input_tokens": inp,
                "output_tokens": out,
                "total_tokens": total,
                "per_agent": per_agent,
            }
            status["usage"] = status["llm"]
        except Exception:
            status["llm"] = {"requests": 0, "successful": 0, "failed": 0,
                            "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                            "per_agent": {}}
            status["usage"] = status["llm"]
        return status


# Compatibility aliases.
CrossingEngine = Engine
SideViewEngine = Engine
PlatformEngine = Engine
TheCrossingEngine = Engine