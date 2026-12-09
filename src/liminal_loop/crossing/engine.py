"""Simulation state for The Crossing scenario."""

from dataclasses import dataclass
from typing import Dict, List, Optional

from .constants import AGENT_COLORS, AGENT_NAMES
from .controller import OfflineController
from .level import Level, load_level, validate_level
from .physics import AgentBody, reset_body, step_all
from .scheduler import CrossingScheduler


class Engine:
    """Crossing scenario engine (side-view platforming)."""

    def __init__(self, level: str = "first_steps", agents: Optional[List[str]] = None,
                 level_obj: Optional[Level] = None):
        self.scenario_name = "The Crossing"
        if level_obj is not None:
            self.level = level_obj
        else:
            self.level = load_level(level)
        validate_level(self.level)
        self.level_id = self.level.id
        self.level_name = self.level.name

        if agents is None:
            agents = ["jay", "mark", "stan"]
        self.agent_ids = list(agents)
        self.agents: Dict[str, AgentBody] = {}
        for aid in self.agent_ids:
            body = AgentBody(
                id=aid,
                name=AGENT_NAMES.get(aid, aid.capitalize()),
                color=AGENT_COLORS.get(aid, "#ffffff"),
            )
            self.agents[aid] = body

        self.selected_agent = self.agent_ids[0] if self.agent_ids else None
        self.controllers = {aid: OfflineController() for aid in self.agent_ids}
        self.scheduler = CrossingScheduler(self)
        for aid in self.agent_ids:
            self.scheduler.set_controller(aid, self.controllers[aid])
        self.last_outcomes = {aid: None for aid in self.agent_ids}
        self.last_outcome = None
        self.tick_count = 0
        self.dt = 1.0 / 60.0
        self.completed = False
        self.exited: set = set()
        self.out_of_bounds: set = set()
        self.failed = False
        self.inputs = {aid: {"left": False, "right": False, "jump": False} for aid in self.agent_ids}

        self.reset()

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

    def reset(self) -> None:
        """Manual reset restoring initial level state."""
        self.exited = set()
        self.out_of_bounds = set()
        self.failed = False
        self.completed = False
        self.tick_count = 0
        self.last_outcomes = {aid: None for aid in self.agent_ids}
        self.last_outcome = None
        self.scheduler.reset()
        for aid in self.agent_ids:
            body = self.agents[aid]
            spawn = self.level.spawns[aid]
            reset_body(body, spawn)
            body.input_left = False
            body.input_right = False
            body.input_jump = False
            body.jump_requested = False
            self.inputs[aid] = {"left": False, "right": False, "jump": False}
        # Initial grounded support check.
        from .physics import solids_list, on_ground
        solids = solids_list(self.level)
        for aid in self.agent_ids:
            body = self.agents[aid]
            if on_ground(body, solids):
                body.grounded = True
                body.vy = 0.0

    def reset_level(self) -> None:
        self.reset()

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

        step_all(list(self.agents.values()), self.level, dt)
        self.tick_count += 1

        # Exit detection.
        for aid in self.agent_ids:
            body = self.agents[aid]
            if body.exited:
                continue
            if body.out_of_bounds:
                self.out_of_bounds.add(aid)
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
            "selected": self.selected_agent,
            "exited": sorted(self.exited),
            "out_of_bounds": sorted(self.out_of_bounds),
            "completed": self.completed,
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
            status["last_outcome"] = self.last_outcome.to_dict() if hasattr(self.last_outcome, "to_dict") else self.last_outcome
        return status


# Compatibility aliases.
CrossingEngine = Engine
SideViewEngine = Engine
PlatformEngine = Engine
TheCrossingEngine = Engine