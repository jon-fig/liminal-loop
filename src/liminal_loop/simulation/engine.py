"""Authoritative simulation. Only the scheduler calls controllers."""
import json
from collections import deque
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

from ..world.grid import shortest_path
from ..world.map_loader import Point, load_map
from . import perception
from .controller import Controller, DecisionContext, DeterministicController, Identity
from .memory import AgentMemory, InMemoryStore, MemoryStore
from .scheduler import DecisionScheduler

ROOT = Path(__file__).resolve().parents[1]


class Door(StrEnum):
    LOCKED = "LOCKED"
    CLOSED = "CLOSED"
    OPEN = "OPEN"


@dataclass
class Result:
    ok: bool
    message: str
    observation: dict = field(default_factory=dict)


@dataclass
class Activity:
    last_action: dict | None = None
    last_result: Result | None = None
    state: str = "Ready"
    destination: Point | None = None


@dataclass
class Movement:
    agent: str
    target: Point
    steps: deque[Point]


class Puzzle:
    """Override on_action to return 'unlock' or 'reset' when a condition fires."""
    def __init__(self, config):
        self.config = config
        self.signals = set()

    def on_action(self, agent, action, result):
        if result.ok and action["action"] in {"inspect", "interact"}:
            self.signals.add((agent, action["action"], action["object_id"]))
        return None


class Engine:
    def __init__(self, root=ROOT, puzzle_type=Puzzle, *,
                 controllers: dict[str, Controller] | None = None, memory_store: MemoryStore | None = None):
        def read(name):
            return json.loads((root / "config" / (name + ".json")).read_text())
        self.config = read("simulation")
        self.map = load_map(root / self.config["map"])
        self.profiles = read("agents")
        self.objects = read("objects")
        fixtures = self.map.fixtures
        if {k for k, v in fixtures.items() if v.kind == "spawn"} != self.profiles.keys():
            raise ValueError("Spawn names must match agent profiles")
        if {k for k, v in fixtures.items() if v.kind in {"document", "door"}} != self.objects.keys():
            raise ValueError("Object names must match metadata")
        self.door_at = {v.pos: k for k, v in fixtures.items() if v.kind == "door"}
        if not set(self.config["puzzle"]["doors"]) <= set(self.door_at.values()):
            raise ValueError("Unknown puzzle door")
        self.store = InMemoryStore() if memory_store is None else memory_store
        self.memory = {a: self.store.load(a) or AgentMemory() for a in self.profiles}
        self.controllers = {a: DeterministicController() for a in self.profiles}
        self.controllers.update(controllers or {})
        self.events = deque(maxlen=512)
        self.conversation = []
        self.tick = self.cycle = 0
        self.puzzle_type = puzzle_type
        self.scheduler = DecisionScheduler(self)
        self.reset()

    @property
    def notes(self):
        return {a: memory.documents for a, memory in self.memory.items()}

    def log(self, agent, event, **data):
        self.events.append(dict(tick=self.tick, cycle=self.cycle, agent=agent, event=event, **data))

    def reset(self):
        self.cycle += 1
        self.positions = {a: self.map.fixtures[a].pos for a in self.profiles}
        self.doors = {k: Door(self.objects[k]["initial_state"]) for k in self.door_at.values()}
        self.puzzle = self.puzzle_type(self.config["puzzle"])
        self.movement: Movement | None = None
        self.recent = {a: deque(maxlen=24) for a in self.profiles}
        self.activity = {a: Activity() for a in self.profiles}
        self.scheduler.restart()
        self._sense_all()
        self.log(None, "Office reset")

    def unlock(self):
        for k in self.puzzle.config["doors"]:
            if self.doors[k] == Door.LOCKED:
                self._set_door(k, Door.CLOSED)
                self.log(None, f"{self.objects[k]['name']} unlocked")

    def _set_door(self, key, state):
        self.doors[key] = state
        pos = self.map.fixtures[key].pos
        for agent, view in self._sense_all().items():
            if pos in view["tiles"]:
                self._event(agent, kind="door", object_id=key, state=state.value,
                            message=f"{self.objects[key]['name']} is {state.value.lower()}")

    def blocked_door(self, p):
        return p in self.door_at and self.doors[self.door_at[p]] != Door.OPEN

    def passable(self, p):
        return self.map.floor(p) and not self.blocked_door(p) and p not in self.positions.values()

    def opaque(self, p):
        return self.map.opaque(p) or self.blocked_door(p)

    def visible(self, agent):
        return perception.visible_tiles(self, agent)

    def observe(self, agent):
        return perception.observe(self, agent)

    def _event(self, agent, **data):
        self.recent[agent].append(dict(tick=self.tick, cycle=self.cycle, **data))

    def _learn(self, agent, view):
        record = self.memory[agent]
        for obj in view["objects"]:
            if obj["id"] not in record.locations:
                self._event(agent, kind="discovery", object_id=obj["id"], message=f'Sighted {obj["name"]}')
        if view["room"] and view["room"] not in record.visited_rooms:
            self._event(agent, kind="entered_room", room=view["room"])
        if record.learn(view, self.tick, self.cycle):
            self.store.save(agent, record)

    def _sense_all(self):
        # Sample at world changes, including intermediate tiles, independent of the viewer.
        views = {agent: self.observe(agent) for agent in self.profiles}
        for agent, view in views.items():
            self._learn(agent, view)
        return views

    def context(self, agent):
        view = self.observe(agent)
        self._learn(agent, view)
        view["recent_events"] = deepcopy(list(self.recent[agent]))
        profile = self.profiles[agent]
        identity = Identity(id=agent, name=profile["name"], gender=profile["gender"],
                            personality=deepcopy(profile["personality"]), preferences=deepcopy(profile["preferences"]))
        previous = self.activity[agent].last_result
        return DecisionContext(identity, view, self.memory[agent].knowledge(),
                               deepcopy(self.memory[agent].entries), asdict(previous) if previous else None)

    def advance(self, manual=None):
        """Run a round of sequential decisions. A puzzle reset ends the round early."""
        cycle = self.cycle
        results = {}
        for _ in self.profiles:
            actor, result = self.scheduler.step_decision(manual)
            results[actor] = result
            if self.cycle != cycle:
                break
        return results

    def act(self, agent, action):
        """Run one submitted action to completion, using the same path as timed play."""
        if self.movement:
            return Result(False, "Movement in progress")
        result = self.start_action(agent, action)
        while self.movement:
            result = self.continue_move()
        return result

    def start_action(self, agent, action):
        if not isinstance(agent, str) or agent not in self.profiles or not isinstance(action, dict):
            return Result(False, "Invalid actor or action")
        if self.movement:
            return Result(False, "Movement in progress")
        self.tick += 1
        self.activity[agent].last_action = deepcopy(action)
        view = self.observe(agent)
        self._learn(agent, view)
        if action.get("action") == "move_to":
            return self._start_move(agent, action.get("target"), view)
        return self._finish(agent, self._apply(agent, action, view))

    def _start_move(self, agent, target, view):
        if not (isinstance(target, (tuple, list)) and len(target) == 2 and all(type(v) is int for v in target)):
            return self._finish(agent, Result(False, "Expected a grid coordinate"))
        target = tuple(target)
        allowed = self.memory[agent].walkable.difference(view["agents"].values())
        path = shortest_path(view["position"], target, allowed.__contains__) if target in allowed else None
        if path is None:
            return self._finish(agent, Result(False, "No known clear route"))
        if not path:
            data = dict(position=target, target=target, arrived=True, status="arrived")
            return self._finish(agent, Result(True, "Already there", data))
        self.movement = Movement(agent, target, deque(path))
        self.activity[agent].state = "Moving"
        self.activity[agent].destination = target
        return self.continue_move(view)

    def continue_move(self, before=None):
        move = self.movement
        agent = move.agent
        if before is None:
            before = self.observe(agent)
        step = move.steps[0]
        if not self.passable(step):
            self._sense_all()
            return self.interrupt_move("Way blocked")
        known_objects = set(self.memory[agent].locations)
        move.steps.popleft()
        self.positions[agent] = step
        after = self._sense_all()[agent]
        if step == move.target:
            return self._end_move("Arrived", arrived=True)
        if after["room"] != before["room"]:
            return self.interrupt_move("Entered a room")
        if after["agents"].keys() - before["agents"].keys():
            return self.interrupt_move("Agent came into view")
        if (self.memory[agent].locations.keys() - known_objects
                or after["known_exits"].keys() - before["known_exits"].keys()):
            return self.interrupt_move("Discovered a fixture")
        obstacles = (set(after["tiles"]) - set(after["walkable"])) | set(after["agents"].values())
        if not obstacles.isdisjoint(move.steps):
            return self.interrupt_move("Route obstructed")
        return Result(True, "Moving", dict(position=step, target=move.target, arrived=False))

    def interrupt_move(self, reason):
        return self._end_move(reason, arrived=False)

    def _end_move(self, reason, arrived):
        move = self.movement
        self.movement = None
        data = dict(position=self.positions[move.agent], target=move.target, arrived=arrived,
                    status="arrived" if arrived else "interrupted")
        return self._finish(move.agent, Result(True, reason, data))

    def _finish(self, agent, result):
        activity = self.activity[agent]
        action = activity.last_action
        activity.last_result = deepcopy(result)
        activity.destination = None
        activity.state = "Awaiting decision"
        if action.get("action") != "wait":
            self.log(agent, result.message, action=deepcopy(action), ok=result.ok)
            if action.get("action") != "speak" or not result.ok:
                self._event(agent, kind="action", action=action.get("action"), message=result.message, ok=result.ok)
        effect = self.puzzle.on_action(agent, action, result)
        if effect == "unlock":
            self.unlock()
        elif effect == "reset":
            self.reset()
        return result

    def _apply(self, agent, action, view):
        verb = action.get("action")
        if verb in ("inspect", "interact"):
            key = action.get("object_id")
            obj = next((o for o in view["objects"] if o["id"] == key and o["near"]), None)
            if obj is None:
                return Result(False, "Nothing within reach")
            source = self.objects[key]
            info = dict(id=key, name=source["name"], description=source["description"])
            if key in self.doors:
                state = self.doors[key]
                if verb == "interact":
                    if state == Door.LOCKED:
                        return Result(False, "Door is locked", dict(id=key, state=state.value))
                    if self.map.fixtures[key].pos in self.positions.values():
                        return Result(False, "Doorway occupied")
                    self._set_door(key, Door.CLOSED if state == Door.OPEN else Door.OPEN)
                info["state"] = self.doors[key].value
            else:
                info.update({k: source[k] for k in ("content", "clue") if k in source})
                if "content" in info:
                    self.memory[agent].read(info, self.tick, self.cycle)
                    self.store.save(agent, self.memory[agent])
            message = info["name"] + (" / " + info["state"] if "state" in info else "")
            return Result(True, message, info)
        if verb == "speak" and isinstance(action.get("message"), str) and action["message"].strip():
            message = action["message"].strip()
            event = dict(kind="speech", speaker=agent, message=message, tick=self.tick, cycle=self.cycle)
            heard = [a for a in self.profiles if a != agent and perception.can_hear(self, a, agent)]
            self.conversation.append(dict(**event, listeners=heard))
            for a in [agent, *heard]:
                self.recent[a].append(event.copy())
            return Result(True, message, dict(message=message))
        if verb == "wait":
            return Result(True, "Waiting")
        return Result(False, "Unknown or malformed action")
