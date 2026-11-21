"""Controller boundary. All fields are private snapshots made for one actor."""
from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import Literal, NotRequired, Protocol, TypedDict

from ..world.map_loader import Point
from .perception import Observation


class Personality(TypedDict):
    summary: str
    tendencies: list[str]
    strengths: list[str]
    weaknesses: list[str]
    adaptability: str


class Preferences(TypedDict):
    travel_distance: int
    company: int


class Identity(TypedDict):
    id: str
    name: str
    gender: str
    personality: Personality
    preferences: Preferences


class Placement(TypedDict):
    slot: int
    letter: str


class Action(TypedDict):
    action: Literal["move", "investigate", "explore", "move_to", "inspect", "interact", "speak", "wait"]
    region_id: NotRequired[str]
    target: NotRequired[Point | str]
    text: NotRequired[str]
    object_id: NotRequired[str]
    message: NotRequired[str]
    input: NotRequired[Placement]


@dataclass
class DecisionContext:
    identity: Identity
    observation: Observation
    knowledge: dict
    memories: list[dict]
    last_result: dict | None
    recent_results: list[dict] = field(default_factory=list)
    cycle: int = 1
    regions: list[dict] = field(default_factory=list)
    navigation: dict = field(default_factory=dict)


class Controller(Protocol):
    def decide(self, context: DecisionContext) -> Action | Awaitable[Action]: ...


@dataclass
class Result:
    ok: bool
    message: str
    observation: dict = field(default_factory=dict)


class DecisionError(Exception):
    """A controller failure with a message suitable for the Overseer."""


class DeterministicController:
    def decide(self, context: DecisionContext) -> Action:
        """Offline exploration policy; no puzzle solution or coordinate choices."""
        for key in context.knowledge["locations"]:
            if key not in context.knowledge["inspections"]:
                return {"action": "investigate", "target": key}
        for region in context.regions:
            if not region["visited"] and region.get("reachable", True):
                return {"action": "move", "target": region["id"]}
        return {"action": "move", "target": context.observation["room"]}
