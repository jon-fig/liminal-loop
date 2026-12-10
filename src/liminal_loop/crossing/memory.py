"""Persistent (session-scoped) memory and failure records for The Crossing."""

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Centralized configurable memory limits.
MEMORY_RECENT_PERSONAL_ACTIONS = 6
MEMORY_SIGNIFICANT_MOVEMENTS = 4
MEMORY_SHARED_RESETS = 3
DETAILED_ATTEMPT_RECORDS = 10


@dataclass
class FailureRecord:
    """Compact, serializable record of a failed attempt trigger."""

    attempt_number: int
    level_id: str
    failed_agent: str
    decision_number: int
    requested_action: Any
    starting_position: List[float]
    last_grounded_position: Optional[List[float]] = None
    final_position: List[float] = field(default_factory=list)
    requested_displacement: float = 0.0
    actual_displacement: float = 0.0
    terrain_geometry: List[Any] = field(default_factory=list)
    failure_reason: str = "out_of_bounds"
    other_agents: Dict[str, Any] = field(default_factory=dict)
    agents_reached_exit: List[str] = field(default_factory=list)
    ticks: Optional[int] = None

    @property
    def last_valid_position(self) -> Optional[List[float]]:
        return self.last_grounded_position

    def to_dict(self) -> Dict[str, Any]:
        return {
            "attempt_number": self.attempt_number,
            "level_id": self.level_id,
            "failed_agent": self.failed_agent,
            "decision_number": self.decision_number,
            "requested_action": self.requested_action,
            "starting_position": list(self.starting_position) if self.starting_position is not None else None,
            "last_grounded_position": (list(self.last_grounded_position)
                                     if self.last_grounded_position is not None else None),
            "last_valid_position": (list(self.last_grounded_position)
                                   if self.last_grounded_position is not None else None),
            "final_position": list(self.final_position) if self.final_position is not None else None,
            "requested_displacement": self.requested_displacement,
            "actual_displacement": self.actual_displacement,
            "terrain_geometry": [list(r) if isinstance(r, (tuple, list)) else r
                                 for r in self.terrain_geometry],
            "failure_reason": self.failure_reason,
            "other_agents": self.other_agents,
            "agents_reached_exit": list(self.agents_reached_exit),
            "ticks": self.ticks,
        }


@dataclass
class AgentCrossingMemory:
    """Bounded session-persistent memory for one Crossing agent."""

    recent_actions: deque = field(
        default_factory=lambda: deque(maxlen=MEMORY_RECENT_PERSONAL_ACTIONS))
    significant_movements: deque = field(
        default_factory=lambda: deque(maxlen=MEMORY_SIGNIFICANT_MOVEMENTS))
    shared_resets: deque = field(
        default_factory=lambda: deque(maxlen=MEMORY_SHARED_RESETS))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "recent_actions": [dict(x) if not isinstance(x, dict) else x
                               for x in list(self.recent_actions)],
            "significant_movements": [dict(x) if not isinstance(x, dict) else x
                                     for x in list(self.significant_movements)],
            "shared_resets": [dict(x) if not isinstance(x, dict) else x
                              for x in list(self.shared_resets)],
        }


# Compatibility aliases.
AgentMemory = AgentCrossingMemory
CrossingMemory = AgentCrossingMemory
PersistentMemory = AgentCrossingMemory
CrossingFailureRecord = FailureRecord
AttemptFailureRecord = FailureRecord


# Alias modules convenience: expose names at module level already.
__all__ = [
    "MEMORY_RECENT_PERSONAL_ACTIONS",
    "MEMORY_SIGNIFICANT_MOVEMENTS",
    "MEMORY_SHARED_RESETS",
    "DETAILED_ATTEMPT_RECORDS",
    "FailureRecord",
    "AgentCrossingMemory",
    "AgentMemory",
]