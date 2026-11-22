"""Individual discoveries and autobiographical entries kept across office resets."""
from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Protocol

from ..world.map_loader import Point
from .perception import Observation


@dataclass
class AgentMemory:
    inspections: dict[str, dict] = field(default_factory=dict)
    documents: dict[str, str] = field(default_factory=dict)
    clues: dict[str, str] = field(default_factory=dict)
    visited_rooms: list[str] = field(default_factory=list)
    visited_tiles: set[Point] = field(default_factory=set)
    observed_tiles: set[Point] = field(default_factory=set)
    walkable: set[Point] = field(default_factory=set)
    locations: dict[str, Point] = field(default_factory=dict)
    known_exits: dict[str, Point] = field(default_factory=dict)
    entries: list[dict] = field(default_factory=list)
    placements: dict[tuple[int, str], bool] = field(default_factory=dict)
    inspected_slots: dict[int, str] = field(default_factory=dict)
    said: deque = field(default_factory=lambda: deque(maxlen=4))
    heard: deque = field(default_factory=lambda: deque(maxlen=8))

    def learn(self, view: Observation, tick: int, cycle: int) -> bool:
        """Update only what this agent sensed. Unseen terrain retains its last known state."""
        room = view["room"]
        seen = {o["id"]: o["pos"] for o in view["objects"]}
        visible_ground = set(view["walkable"])
        blocked = set(view["tiles"]) - visible_ground
        changed = (view["position"] not in self.visited_tiles
                   or not set(view["tiles"]) <= self.observed_tiles
                   or not visible_ground <= self.walkable or not self.walkable.isdisjoint(blocked)
                   or not seen.items() <= self.locations.items() or self.known_exits != view["known_exits"])
        self.observed_tiles.update(view["tiles"])
        self.walkable.difference_update(blocked)
        self.walkable.update(visible_ground)
        self.visited_tiles.add(view["position"])
        self.locations.update(seen)
        self.known_exits.update(view["known_exits"])
        for obj in view["objects"]:
            if obj.get("terminal"):
                for slot, letter in obj["terminal"].get("correct", {}).items():
                    try:
                        slot = int(slot)
                    except (TypeError, ValueError):
                        continue
                    if slot not in self.inspected_slots:
                        self.inspected_slots[slot] = letter
                        self.remember_placement(slot, letter, True, tick, cycle)
        if room and room not in self.visited_rooms:
            self.visited_rooms.append(room)
            self.entries.append(dict(kind="entered_room", room=room, tick=tick, cycle=cycle))
            changed = True
        return changed

    def read(self, document, tick, cycle):
        key = document["id"]
        if key not in self.documents:
            self.entries.append(dict(kind="read_document", object_id=key, tick=tick, cycle=cycle))
        self.documents[key] = document["content"]
        if "clue" in document:
            self.clues[key] = document["clue"]

    def remember_placement(self, slot, letter, correct, tick, cycle):
        if (slot, letter) not in self.placements:
            self.placements[slot, letter] = correct
            self.entries.append(dict(kind="placement", slot=slot, letter=letter,
                                     correct=correct, tick=tick, cycle=cycle))

    def hear(self, event):
        self.heard.append(dict(speaker=event["speaker"], message=event["message"][:400],
                               tick=event["tick"], cycle=event["cycle"]))

    def knowledge(self):
        """A detached, serializable snapshot for a controller or inspector."""
        return dict(inspections=deepcopy(self.inspections), documents=dict(self.documents), clues=dict(self.clues),
                    visited_rooms=list(self.visited_rooms), visited_tiles=sorted(self.visited_tiles),
                    observed_tiles=sorted(self.observed_tiles), walkable=sorted(self.walkable), locations=dict(self.locations),
                    known_exits=dict(self.known_exits), inspected_slots=dict(self.inspected_slots),
                    said=deepcopy(list(self.said)), heard=deepcopy(list(self.heard)),
                    placements=[dict(slot=s, letter=l, correct=ok) for (s, l), ok in self.placements.items()])


class MemoryStore(Protocol):
    def load(self, agent: str) -> AgentMemory | None: ...
    def save(self, agent: str, memory: AgentMemory) -> None: ...


class InMemoryStore:
    def __init__(self):
        self._records: dict[str, AgentMemory] = {}

    def load(self, agent):
        return deepcopy(self._records.get(agent))

    def save(self, agent, memory):
        self._records[agent] = deepcopy(memory)
