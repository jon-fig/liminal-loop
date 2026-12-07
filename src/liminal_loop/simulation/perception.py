"""Translate authoritative geometry and fixtures into private, JSON-ready senses."""
from copy import deepcopy
from typing import NotRequired, TypedDict

from ..world.grid import distance, line_of_sight, neighbors
from ..world.map_loader import Point


class SeenObject(TypedDict):
    id: str
    name: str
    kind: str
    pos: Point
    distance: int
    near: bool
    state: NotRequired[str]
    terminal: NotRequired[dict]


class Observation(TypedDict):
    agent_id: str
    position: Point
    room: str | None
    tiles: list[Point]
    walkable: list[Point]
    agents: dict[str, Point]
    objects: list[SeenObject]
    exits: dict[int, Point]         # Immediate available steps, N/E/S/W.
    known_exits: dict[str, Point]   # Sighted thresholds and doors, across visits.
    recent_events: list[dict]


def in_radius(origin, target, radius):
    return (origin[0]-target[0])**2 + (origin[1]-target[1])**2 <= radius**2


def vision_radius(world, agent):
    return world.profiles[agent].get("vision_radius", world.config["vision_radius"])


def visible_tiles(world, agent):
    origin = x, y = world.positions[agent]
    radius = vision_radius(world, agent)
    return {(i, j)
            for j in range(max(0, y-radius), min(world.map.height, y+radius+1))
            for i in range(max(0, x-radius), min(world.map.width, x+radius+1))
            if in_radius(origin, (i, j), radius) and line_of_sight(origin, (i, j), world.opaque)}


def can_hear(world, listener, speaker):
    origin, source = world.positions[listener], world.positions[speaker]
    radius = world.profiles[listener].get("hearing_radius", world.config["hearing_radius"])
    return in_radius(origin, source, radius) and line_of_sight(origin, source, world.opaque)


def observe(world, agent) -> Observation:
    """Fresh read-only projection. Looking through the inspector cannot teach an agent."""
    pos = world.positions[agent]
    tiles = visible_tiles(world, agent)
    walkable = {p for p in tiles if world.map.floor(p) and not world.blocked_door(p)}
    agents = {k: p for k, p in world.positions.items() if k != agent and k not in world.escaped and p in tiles}
    if getattr(world, "overseer_position", None) in tiles:
        agents["overseer"] = world.overseer_position
    known_exits = dict(world.memory[agent].known_exits)
    objects = []
    for f in world.map.fixtures.values():
        if f.pos not in tiles or f.kind == "spawn":
            continue
        if f.kind in {"passage", "door", "exit"}:
            known_exits[f.id] = f.pos
        if f.kind in {"passage", "exit"}:
            continue
        steps = distance(pos, f.pos)
        item = SeenObject(id=f.id, kind=f.kind, name=world.objects[f.id]["name"], pos=f.pos,
                          distance=steps, near=steps <= 1)
        if f.kind == "door":
            item["state"] = world.doors[f.id].value
        if f.kind == "terminal" and item["near"]:
            item["terminal"] = world.puzzle.public()
            attempts = [attempt for attempt in world.attempts
                        if attempt.get("actor") == agent and attempt.get("cycle") == world.cycle
                        and attempt.get("outcome") == "incorrect"]
            rejected = [dict(slot=attempt["slot"], letter=attempt["letter"])
                        for attempt in attempts if "slot" in attempt]
            item["terminal"]["recent_rejected_guesses"] = rejected[-6:]
            rejected_words = [attempt["word"] for attempt in attempts if "word" in attempt]
            item["terminal"]["recent_rejected_words"] = rejected_words[-6:]
            recent_failures = len(attempts[-5:])
            if recent_failures >= 3:
                item["terminal"]["strategy_reminder"] = (
                    "Several recent terminal attempts have failed. Review clues or discuss findings with a teammate.")
        objects.append(item)
    return Observation(
        agent_id=agent, room=world.map.rooms.get(pos), position=pos, tiles=sorted(tiles),
        walkable=sorted(walkable), objects=objects, agents=agents, known_exits=known_exits,
        exits={i: p for i, p in enumerate(neighbors(pos)) if p in walkable and p not in agents.values()},
        recent_events=deepcopy(list(world.recent[agent])),
    )
