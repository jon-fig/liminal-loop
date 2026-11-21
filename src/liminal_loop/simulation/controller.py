"""Controller boundary. All fields are private snapshots made for one actor."""
from collections import Counter
from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import Literal, NotRequired, Protocol, TypedDict

from ..world.grid import distance, neighbors, routes_from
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
    action: Literal["explore", "move_to", "inspect", "interact", "speak", "wait"]
    region_id: NotRequired[str]
    target: NotRequired[Point]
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
        view = context.observation
        knowledge = context.knowledge
        preferences = context.identity["preferences"]
        pos = view["position"]
        peers = view["agents"].values()
        previous = (context.last_result or {}).get("observation", {})
        if "content" in previous and peers:
            return {"action": "speak", "message": f'I read the {previous["name"].lower()}.'}

        documents = [o for o in view["objects"]
                     if o["kind"] in {"document", "painting"} and o["id"] not in knowledge["documents"]]
        for obj in sorted(documents, key=lambda o: o["distance"]):
            if obj["near"]:
                return {"action": "inspect", "object_id": obj["id"]}
        for obj in view["objects"]:
            if obj["near"] and obj.get("state") == "CLOSED":
                return {"action": "interact", "object_id": obj["id"]}

        ground = set(knowledge["walkable"]).difference(peers)
        reachable = routes_from(pos, ground.__contains__)
        approaches = [p for obj in documents for p in neighbors(obj["pos"]) if p in reachable]
        if approaches:
            return {"action": "move_to", "target": min(approaches, key=lambda p: distance(p, pos))}

        visited = set(knowledge["visited_tiles"])
        visible = set(view["walkable"])
        heard = Counter(ev["speaker"] for ev in view["recent_events"] if ev["kind"] == "speech")
        # Familiar voices gently influence a tie between otherwise equal exploration targets.
        company = {a: preferences["company"] + min(3, heard[a])/2 for a in view["agents"]}

        def preference(p):
            social = -sum(company[a] * distance(p, other) for a, other in view["agents"].items())
            return (p not in visited, p in visible, -abs(distance(p, pos) - preferences["travel_distance"]),
                    social)

        candidates = [p for p in reachable if p != pos]
        if candidates:
            return {"action": "move_to", "target": max(candidates, key=preference)}
        return {"action": "wait"}
