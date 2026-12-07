"""Authoritative simulation. Only the scheduler calls controllers."""
import json
import os
import time
from collections import deque
from copy import deepcopy
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

from ..world.grid import line_of_sight, neighbors, path_to, routes_from, routes_with_depth, shortest_path
from ..world.map_loader import Point, load_map
from . import exploration, perception
from .controller import Controller, DecisionContext, DeterministicController, Identity, Result
from .memory import AgentMemory, InMemoryStore, MemoryStore
from .puzzle import Puzzle
from .roster import participants
from .scheduler import DecisionScheduler

ROOT = Path(__file__).resolve().parents[1]
MAX_INSPECTION_REPLANS = 2
MAX_ROUTE_REPLANS = 2


class Door(StrEnum):
    LOCKED = "LOCKED"
    CLOSED = "CLOSED"
    OPEN = "OPEN"


@dataclass
class Activity:
    observed_before: int = 0
    last_action: dict | None = None
    last_result: Result | None = None
    state: str = "Ready"
    destination: Point | None = None


@dataclass
class Movement:
    agent: str
    target: Point
    steps: deque[Point]
    start: Point
    inspect_id: str | None = None
    goal: str | None = None
    replans: int = 0
    target_agent: str | None = None
    authoritative: bool = False


class Engine:
    def __init__(self, root=ROOT, puzzle_type=Puzzle, *, active_agents=None,
                 controllers: dict[str, Controller] | None = None, memory_store: MemoryStore | None = None):
        def read(name):
            return json.loads((root / "config" / (name + ".json")).read_text())
        self.config = read("simulation")
        self.map = load_map(root / self.config["map"])
        self.roster = read("agents")
        active = participants(self.roster if active_agents is None else active_agents, self.roster)
        self.profiles = {a: self.roster[a] for a in active}
        self.objects = read("objects")
        fixtures = self.map.fixtures
        if {k for k, v in fixtures.items() if v.kind == "spawn"} != self.roster.keys():
            raise ValueError("Spawn names must match agent profiles")
        if {k for k, v in fixtures.items() if v.kind in {"document", "painting", "terminal", "door"}} != self.objects.keys():
            raise ValueError("Object names must match metadata")
        self.door_at = {v.pos: k for k, v in fixtures.items() if v.kind == "door"}
        self.exit_at = {f.pos: f.door for f in fixtures.values() if f.kind == "exit"}
        if (set(self.config["puzzle"]["doors"]) != set(self.exit_at.values())
                or {f.id for f in fixtures.values() if f.kind == "terminal"} != {self.config["puzzle"]["id"]}):
            raise ValueError("Puzzle needs its terminal and an exit threshold for each door")
        self.store = InMemoryStore() if memory_store is None else memory_store
        self.memory = {a: self.store.load(a) or AgentMemory() for a in self.profiles}
        self.controllers = {a: DeterministicController() for a in self.roster}
        self.controllers.update(controllers or {})
        self.puzzle_type = puzzle_type
        self.scheduler = DecisionScheduler(self)
        self._start_experiment()

    def _start_experiment(self):
        self.started_at = time.monotonic()
        self.finished_at = None
        self.goals = {a: deque(maxlen=8) for a in self.profiles}
        self.events = deque(maxlen=512)
        self.world_activity = deque(maxlen=128)
        self._activity_id = 0
        self.conversation = []
        self.attempts = deque(maxlen=128)
        self.cycle_history = []
        self.placement_totals = {"correct": 0, "incorrect": 0}
        self.tick = self.cycle = 0
        self.escaped = {}
        self.reset()

    @property
    def can_select_participants(self):
        return not (self.scheduler.running or self.scheduler.single_step or self.scheduler.pending or self.movement)

    def restart_experiment(self, active_agents=None):
        if active_agents is not None:
            if not self.can_select_participants:
                raise ValueError("Pause and finish pending movement or requests before changing participants.")
            active = participants(active_agents, self.roster)
            self.profiles = {a: self.roster[a] for a in active}
            self.scheduler.order = active
        self.scheduler.pause()
        self.memory = {a: AgentMemory() for a in self.profiles}
        for agent, controller in self.controllers.items():
            self.store.save(agent, self.memory.get(agent, AgentMemory()))
            if hasattr(controller, "reset_diagnostics"):
                controller.reset_diagnostics()
        self._start_experiment()

    @property
    def complete(self):
        return len(self.escaped) == len(self.profiles)

    def summary(self):
        diagnostics = {a: self.scheduler.diagnostics(a) for a in self.profiles}
        usage = {k: sum(d.get(k, 0) for d in diagnostics.values())
                 for k in ("requests", "usage_reports", "input_tokens", "output_tokens", "total_tokens", "provider_errors")}
        elapsed = (self.finished_at or time.monotonic()) - self.started_at
        return dict(active_count=len(self.profiles), elapsed_seconds=elapsed,
                    average_tpm=60*usage["total_tokens"]/elapsed if elapsed > 0 else 0,
                    cycle=self.cycle, tick=self.tick, complete=self.complete, escaped=deepcopy(self.escaped),
                    placements=dict(self.placement_totals), llm=usage, agents=diagnostics)

    def save_snapshot(self, path):
        """Write a JSON checkpoint at a stable world decision boundary."""
        if self.scheduler.pending is not None or self.movement is not None:
            raise ValueError("Snapshots require no pending provider request or movement.")
        def pack(value):
            if isinstance(value, deque): return {"$deque": [pack(v) for v in value], "maxlen": value.maxlen}
            if isinstance(value, set): return {"$set": [pack(v) for v in sorted(value)]}
            if isinstance(value, tuple): return {"$tuple": [pack(v) for v in value]}
            if isinstance(value, dict): return {"$mapping": [[pack(k), pack(v)] for k, v in value.items()]}
            if hasattr(value, "__dataclass_fields__"): return {"$dataclass": type(value).__name__, "value": pack(asdict(value))}
            if isinstance(value, list): return [pack(v) for v in value]
            return value
        payload = dict(version=1, agents=list(self.profiles), state=pack({
            "cycle": self.cycle, "tick": self.tick, "positions": self.positions, "overseer_position": self.overseer_position,
            "elapsed": max(0.0, time.monotonic() - self.started_at), "finished": self.finished_at is not None,
            "doors": {k: v.value for k, v in self.doors.items()}, "puzzle": {"signals": self.puzzle.signals,
                "correct": self.puzzle.correct, "wrong": self.puzzle.wrong,
                "wrong_words": getattr(self.puzzle, "wrong_words", set())}, "placed_by": self.placed_by,
            "escaped": self.escaped, "departure_views": self.departure_views, "memory": self.memory,
            "recent": self.recent, "recent_results": self.recent_results, "activity": self.activity,
            "reservations": self.reservations, "goals": self.goals, "events": self.events,
            "world_activity": self.world_activity, "activity_id": self._activity_id,
            "conversation": self.conversation, "attempts": self.attempts, "cycle_history": self.cycle_history,
            "placement_totals": self.placement_totals, "scheduler": {"index": self.scheduler.index,
                "elapsed": self.scheduler.elapsed},
        }) )
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, destination)

    def load_snapshot(self, path):
        """Validate a checkpoint fully before replacing live simulation state."""
        if self.movement is not None:
            raise ValueError("Snapshots can only be loaded at a decision boundary with no active movement.")
        def unpack(value):
            if isinstance(value, list): return [unpack(v) for v in value]
            if not isinstance(value, dict): return value
            if "$tuple" in value: return tuple(unpack(v) for v in value["$tuple"])
            if "$set" in value: return set(unpack(v) for v in value["$set"])
            if "$deque" in value: return deque((unpack(v) for v in value["$deque"]), maxlen=value["maxlen"])
            if "$mapping" in value: return {unpack(k): unpack(v) for k, v in value["$mapping"]}
            if "$dataclass" in value:
                cls = {"AgentMemory": AgentMemory, "Activity": Activity}.get(value["$dataclass"])
                if cls is None: raise ValueError("Snapshot contains an unsupported record type.")
                data = unpack(value["value"])
                if cls is AgentMemory:
                    data["said"] = deque(data["said"], maxlen=4); data["heard"] = deque(data["heard"], maxlen=8)
                if cls is Activity:
                    if data.get("destination") is not None:
                        data["destination"] = tuple(data["destination"])
                    # Activity.last_result is a Result dataclass. asdict() flattened
                    # it to a plain mapping when saving, so rebuild it here; the
                    # engine and inspector both expect a dataclass instance.
                    if data.get("last_result") is not None:
                        data["last_result"] = Result(**data["last_result"])
                return cls(**data)
            raise ValueError("Snapshot contains an unsupported value.")
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if set(payload) != {"version", "agents", "state"} or payload["version"] != 1 or payload["agents"] != list(self.profiles):
                raise ValueError("Snapshot version or agent roster does not match.")
            state = unpack(payload["state"])
            required = {"cycle", "tick", "positions", "overseer_position", "elapsed", "finished", "doors", "puzzle", "placed_by", "escaped",
                        "departure_views", "memory", "recent", "recent_results", "activity", "reservations", "goals",
                        "events", "world_activity", "activity_id", "conversation", "attempts", "cycle_history",
                        "placement_totals", "scheduler"}
            if set(state) != required or type(state["cycle"]) is not int or state["cycle"] < 1 or type(state["tick"]) is not int or state["tick"] < 0:
                raise ValueError("Snapshot state is malformed.")
            if set(state["positions"]) != set(self.profiles) or set(state["memory"]) != set(self.profiles):
                raise ValueError("Snapshot agent state does not match.")
            if any(len(pos) != 2 or any(type(v) is not int for v in pos)
                   for pos in [*state["positions"].values(), state["overseer_position"]]):
                raise ValueError("Snapshot contains an invalid position.")
            if any(not self.map.floor(tuple(pos)) for pos in state["positions"].values()) or not self.map.floor(tuple(state["overseer_position"])):
                raise ValueError("Snapshot contains an invalid position.")
            active_positions = [tuple(pos) for agent, pos in state["positions"].items() if agent not in state["escaped"]]
            if len(active_positions) != len(set(active_positions)) or tuple(state["overseer_position"]) in active_positions:
                raise ValueError("Snapshot contains overlapping actors.")
            if (set(state["doors"]) != set(self.doors)
                    or set(state["puzzle"]) not in ({"signals", "correct", "wrong"},
                                                    {"signals", "correct", "wrong", "wrong_words"})):
                raise ValueError("Snapshot puzzle or door state is malformed.")
            if any(v not in {s.value for s in Door} for v in state["doors"].values()):
                raise ValueError("Snapshot contains an invalid door state.")
            if (not isinstance(state["puzzle"]["correct"], dict) or not isinstance(state["puzzle"]["wrong"], set)
                    or not isinstance(state["puzzle"]["signals"], set)):
                raise ValueError("Snapshot terminal state is invalid.")
            if ("wrong_words" in state["puzzle"]
                    and (not isinstance(state["puzzle"]["wrong_words"], set)
                         or any(not isinstance(word, str) or len(word) > 80 or not word.isalpha()
                                for word in state["puzzle"]["wrong_words"]))):
                raise ValueError("Snapshot terminal state is invalid.")
            if any(type(slot) is not int or not 0 <= slot < 14 or letter not in "ADGINV" for slot, letter in state["puzzle"]["correct"].items()):
                raise ValueError("Snapshot terminal state is invalid.")
            if any(not isinstance(pair, tuple) or len(pair) != 2 or type(pair[0]) is not int
                   or not 0 <= pair[0] < 14 or pair[1] not in "ADGINV" for pair in state["puzzle"]["wrong"]):
                raise ValueError("Snapshot terminal state is invalid.")
            if not isinstance(state["scheduler"], dict) or type(state["scheduler"].get("index")) is not int or not isinstance(state["scheduler"].get("elapsed"), (int, float)):
                raise ValueError("Snapshot scheduler state is invalid.")
            if not isinstance(state["elapsed"], (int, float)) or state["elapsed"] < 0 or type(state["finished"]) is not bool:
                raise ValueError("Snapshot experiment clock is invalid.")
            if any(not isinstance(v, AgentMemory) for v in state["memory"].values()):
                raise ValueError("Snapshot memory state is invalid.")
        except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError("Snapshot file is missing, corrupt, or malformed.") from exc
        self.scheduler.pause()
        if self.scheduler.pending is not None:
            # Cancellation is asynchronous; refuse restoration until the scheduler
            # has polled the cancelled task so its response cannot be dispatched.
            self.scheduler.cancel_request()
            raise ValueError("Pending provider request cancelled; retry loading at the next decision boundary.")
        self.cycle, self.tick = state.pop("cycle"), state.pop("tick")
        self.positions, self.overseer_position = state.pop("positions"), tuple(state.pop("overseer_position"))
        self.doors = {k: Door(v) for k, v in state.pop("doors").items()}
        puzzle = state.pop("puzzle")
        self.puzzle = self.puzzle_type(self.config["puzzle"])
        self.puzzle.signals, self.puzzle.correct, self.puzzle.wrong = puzzle["signals"], puzzle["correct"], puzzle["wrong"]
        self.puzzle.wrong_words = puzzle.get("wrong_words", set())
        for key, value in state.items():
            if key in {"scheduler", "elapsed", "finished"}: continue
            setattr(self, {"activity_id": "_activity_id"}.get(key, key), value)
        self.scheduler.restart()
        self.scheduler.index = state["scheduler"]["index"] % len(self.scheduler.order)
        self.scheduler.elapsed = float(state["scheduler"]["elapsed"])
        self.movement = None
        self.started_at = time.monotonic() - float(state["elapsed"])
        self.finished_at = time.monotonic() if state["finished"] else None

    @property
    def notes(self):
        return {a: memory.documents for a, memory in self.memory.items()}

    def log(self, agent, event, **data):
        self.events.append(dict(tick=self.tick, cycle=self.cycle, agent=agent, event=event, **data))

    def activity_event(self, kind, actor=None, target=None, summary=None):
        """Append a bounded, deterministic world activity record."""
        actor_pos = self.positions.get(actor, self.overseer_position if actor == "overseer" else None)
        self._activity_id += 1
        observers = [agent for agent in self.profiles if agent in self.positions and agent not in self.escaped
                     and actor_pos is not None and actor_pos in self.visible(agent)]
        self.world_activity.append(dict(id=f"event_{self._activity_id}", tick=self.tick,
                                        type=kind, actor=actor, target=target,
                                        visibility="observable", observers=observers,
                                        summary=summary or kind))

    def _agent_activity(self, agent):
        activity = self.activity.get(agent)
        if agent in self.escaped:
            return "escaped"
        if not activity or not activity.last_action:
            return "idle"
        if activity.state != "Moving":
            return "idle"
        action = activity.last_action
        verb, target = action.get("action"), action.get("target")
        if verb == "investigate":
            return "using_" + str(target)
        if verb == "move":
            return "moving_to_" + str(target)
        if verb == "speak":
            return "speaking"
        return activity.state.lower().replace(" ", "_")

    def activity_summary(self, agent):
        """Compact, private projection of events witnessed by this agent."""
        summaries = [event["summary"] for event in self.world_activity
                     if event["visibility"] == "observable"
                     and (event["actor"] == agent or event["target"] == agent
                          or agent in event.get("observers", []))]
        return dict(recent_observations=summaries[-4:])

    def reset(self):
        if self.complete:
            return
        self.cycle += 1
        self.positions = {a: self.map.fixtures[a].pos for a in self.profiles}
        self.overseer_position = next(p for p in sorted(self.map.rooms) if self.map.floor(p)
                                      and p not in self.positions.values()
                                      and all(self.map.floor(q) for q in ((p[0], p[1]-1), (p[0]+1, p[1]),
                                                                          (p[0], p[1]+1), (p[0]-1, p[1]))))
        self.doors = {k: Door(self.objects[k]["initial_state"]) for k in self.door_at.values()}
        self.puzzle = self.puzzle_type(self.config["puzzle"])
        self.placed_by = {}
        self.escaped = {}
        self.departure_views = {}
        self.movement: Movement | None = None
        self.recent = {a: deque(maxlen=24) for a in self.profiles}
        self.recent_results = {a: deque(maxlen=5) for a in self.profiles}
        self.activity = {a: Activity() for a in self.profiles}
        self.reservations = {}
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
        return self.map.floor(p) and not self.blocked_door(p) and not self.occupied(p)

    def _manual_walkable(self, agent):
        """Authoritative floor for Overseer-directed manual movement only.

        Controllers keep using the agent's personally observed map; manual
        commands are an administrative shortcut for testing the office.
        """
        cells = {(x, y) for y in range(self.map.height) for x in range(self.map.width)
                 if self.map.floor((x, y)) and not self.blocked_door((x, y))}
        blocked = {pos for actor, pos in self.positions.items()
                   if actor != agent and actor not in self.escaped}
        blocked.add(self.overseer_position)
        return cells.difference(blocked)

    def occupied(self, p):
        return p == getattr(self, "overseer_position", None) or any(
            pos == p and agent not in self.escaped for agent, pos in self.positions.items())

    def opaque(self, p):
        return self.map.opaque(p) or self.blocked_door(p)

    def visible(self, agent):
        if agent in self.escaped:
            return set(self.departure_views[agent]["tiles"])
        return perception.visible_tiles(self, agent)

    def observe(self, agent):
        if agent in self.escaped:
            return deepcopy(self.departure_views[agent])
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
        views = {agent: self.observe(agent) for agent in self.profiles if agent not in self.escaped}
        for agent, view in views.items():
            self._learn(agent, view)
        return views

    def context(self, agent):
        view = self.observe(agent)
        if agent not in self.escaped:
            self._learn(agent, view)
        view["recent_events"] = deepcopy(list(self.recent[agent]))
        view["nearby_agents"] = [dict(id=other, name=(self.profiles[other]["name"] if other in self.profiles else "Overseer"),
                                      activity=(self._agent_activity(other) if other in self.profiles else "observing"),
                                      location=self.map.rooms.get(pos))
                                  for other, pos in view["agents"].items()]
        view["activity_summary"] = self.activity_summary(agent)
        profile = self.profiles[agent]
        identity = Identity(id=agent, name=profile["name"], gender=profile["gender"],
                            personality=deepcopy(profile["personality"]), preferences=deepcopy(profile["preferences"]))
        previous = self.activity[agent].last_result
        moving = self.movement
        reachable = routes_from(view["position"], lambda p: p not in self.exit_at and self.passable(p))
        reachable_regions = {self.map.rooms.get(p) for p in reachable}
        return DecisionContext(identity, view, self.memory[agent].knowledge(),
                               deepcopy(self.memory[agent].entries), asdict(previous) if previous else None,
                               deepcopy(list(self.recent_results[agent])), self.cycle,
                               regions=[dict(id=name, visited=name in self.memory[agent].visited_rooms,
                                             reachable=name in reachable_regions)
                                        for name in sorted(set(self.map.rooms.values()))],
                               navigation=dict(goal=moving.goal if moving and moving.agent == agent else None,
                                               destination=self.activity[agent].destination,
                                               active=bool(moving and moving.agent == agent),
                                               recent=deepcopy(list(self.goals[agent]))[-4:]))

    def advance(self, manual=None):
        """Run a round of sequential decisions. A puzzle reset ends the round early."""
        cycle = self.cycle
        results = {}
        for _ in range(len(self.profiles) - len(self.escaped)):
            actor, result = self.scheduler.step_decision(manual)
            results[actor] = result
            if self.cycle != cycle or self.complete or self.scheduler.error:
                break
        return results

    def act(self, agent, action, *, manual=False):
        """Run one submitted action to completion, using the same path as timed play.

        ``manual`` is the Overseer console override: agent-directed movement may
        route through floor the employee has not personally observed yet.
        """
        if self.movement:
            if isinstance(action, dict) and action.get("action") == "speak" and agent != self.movement.agent:
                return self._busy_speech(agent, action)
            return Result(False, "Movement in progress")
        if isinstance(agent, str) and agent in self.profiles and agent not in self.escaped:
            self.scheduler.cancel_request()
        result = self.start_action(agent, action, manual=manual)
        while self.movement:
            result = self.continue_move()
        return result

    def start_action(self, agent, action, *, manual=False):
        if not isinstance(agent, str) or agent not in self.profiles or not isinstance(action, dict):
            return Result(False, "Invalid actor or action")
        if not isinstance(action.get("action"), str):
            return Result(False, "Invalid action name", dict(status="failed", reason="invalid_action"))
        if agent in self.escaped:
            return Result(False, "Already escaped")
        if self.movement:
            if isinstance(action, dict) and action.get("action") == "speak" and agent != self.movement.agent:
                return self._busy_speech(agent, action)
            return Result(False, "Movement in progress")
        self.tick += 1
        self.activity[agent].observed_before = len(self.memory[agent].observed_tiles)
        self.activity[agent].last_action = deepcopy(action)
        view = self.observe(agent)
        self._learn(agent, view)
        if action.get("action") in {"move", "investigate"} or (action.get("action") == "speak" and "target" in action):
            from ..llm.actions import valid_action
            if not valid_action(action):
                return self._finish(agent, Result(False, "Malformed action", dict(reason="invalid_action")))
            target = action["target"]
            if action["action"] == "move":
                return self._start_region(agent, target, view)
            if action["action"] == "investigate":
                if target not in self.memory[agent].locations:
                    return self._finish(agent, Result(False, "Unknown target", dict(reason="unknown_target")))
                if target in self.memory[agent].documents and "input" not in action:
                    return self._finish(agent, Result(True, "Already investigated; reading retained in memory",
                                                      dict(reason="already_investigated", id=target)))
                if "input" in action and target != self.puzzle.config["id"]:
                    return self._finish(agent, Result(False, "Target does not accept input", dict(reason="invalid_input")))
                holder = self.reservations.get(target)
                if holder and holder != agent:
                    return self._finish(agent, Result(False, f"{self.profiles[holder]['name']} is using that fixture.",
                                                      dict(status="blocked", reason="target_busy", occupied_by=holder)))
                if target == self.puzzle.config["id"]:
                    approach = {self.map.fixtures[target].pos, *neighbors(self.map.fixtures[target].pos)}
                    other = next((a for a, pos in self.positions.items()
                                  if a != agent and a not in self.escaped and pos in approach), None)
                    if other:
                        return self._finish(agent, Result(False, f"{self.profiles[other]['name']} is occupying the terminal approach.",
                                                          dict(status="blocked", reason="target_busy", occupied_by=other)))
                    self.reservations[target] = agent
                    self.activity_event("interaction_started", agent, target,
                                        f"{self.profiles[agent]['name']} is using {self.objects[target]['name']}.")
                self.movement = Movement(agent, self.memory[agent].locations[target], deque(), view["position"], inspect_id=target)
                return self.continue_move(view)
            if target == agent or (target not in self.profiles and target != "overseer"):
                return self._finish(agent, Result(False, "Invalid recipient.", dict(status="failed", reason="invalid_recipient")))
            if target in self.escaped:
                return self._finish(agent, Result(False, "Recipient is unavailable.", dict(status="failed", reason="recipient_unavailable")))
            if target != "overseer" and not perception.can_hear(self, target, agent):
                return self._finish(agent, Result(False, "Listener out of range", dict(reason="out_of_range")))
            return self._finish(agent, self._apply(
                agent, dict(action="speak", target=target, message=action["text"]), view))
        if action.get("action") == "move_to":
            return self._start_move(agent, action.get("target"), view, authoritative=manual)
        if action.get("action") == "explore":
            return self._start_explore(agent, action.get("region_id"), view)
        if action.get("action") == "inspect":
            key = action.get("object_id")
            locations = self.memory[agent].locations
            if isinstance(key, str) and key in locations:
                self.movement = Movement(agent, locations[key], deque(), view["position"], inspect_id=key)
                return self.continue_move(view)
        return self._finish(agent, self._apply(agent, action, view))

    def _busy_speech(self, agent, action):
        """Deliver an out-of-turn message without advancing or cancelling the active route."""
        from ..llm.actions import valid_action
        if not isinstance(agent, str) or agent not in self.profiles or agent in self.escaped or not valid_action(action):
            return Result(False, "Invalid speech", dict(status="failed", reason="invalid_action"))
        target = action["target"]
        if target == agent or (target not in self.profiles and target != "overseer"):
            return Result(False, "Invalid recipient.", dict(status="failed", reason="invalid_recipient"))
        if target in self.escaped:
            return Result(False, "Recipient is unavailable.", dict(status="failed", reason="recipient_unavailable"))
        if target != "overseer" and not perception.can_hear(self, target, agent):
            return Result(False, "Listener out of range", dict(status="failed", reason="out_of_range"))
        result = self._apply(agent, dict(action="speak", target=target, message=action["text"]),
                             self.observe(agent))
        result.observation.update(action="speak", target=target, status="completed")
        return result

    def _start_region(self, agent, target, view):
        if target == "away":
            fixture = next((key for key, holder in self.reservations.items() if holder == agent), None)
            if fixture is None:
                fixture = next((key for key, item in self.map.fixtures.items() if item.kind == "terminal"
                                and view["position"] in {item.pos, *neighbors(item.pos)}), None)
            if fixture is None:
                return self._finish(agent, Result(False, "You are not occupying a fixture interaction area.",
                                                  dict(reason="no_interaction_to_yield")))
            approach = {self.map.fixtures[fixture].pos, *neighbors(self.map.fixtures[fixture].pos)}
            reachable = routes_from(view["position"], lambda p: p not in self.exit_at and self.passable(p))
            safe = [p for p in reachable if p not in approach and not any(
                p in ({self.map.fixtures[key].pos, *neighbors(self.map.fixtures[key].pos)})
                for key in self.reservations if key != fixture)]
            if not safe:
                self.reservations.pop(fixture, None)
                self.activity_event("interaction_interrupted", agent, fixture,
                                    f"{self.profiles[agent]['name']} yielded {self.objects[fixture]['name']} access.")
                return self._finish(agent, Result(False, "No safe nearby place is reachable to yield the fixture.",
                                                  dict(reason="yield_unreachable", fixture=fixture)))
            target_pos = min(safe, key=lambda p: (len(reachable[p]), p))
            self.reservations.pop(fixture, None)
            self.activity_event("interaction_interrupted", agent, fixture,
                                f"{self.profiles[agent]['name']} yielded {self.objects[fixture]['name']} access.")
            self.movement = Movement(agent, target_pos, deque(path_to(reachable, target_pos)), view["position"], goal="away")
            self.activity[agent].state = "Moving"
            self.activity[agent].destination = target_pos
            return self.continue_move(view)
        if target in self.profiles:
            return self._start_agent(agent, target, view)
        cells = {p for p, name in self.map.rooms.items() if name == target and self.map.floor(p)}
        if not cells:
            return self._finish(agent, Result(False, "Unknown region", dict(reason="unknown_region")))
        if view["room"] == target:
            return self._finish(agent, Result(True, "Already in region", dict(reason="already_in_region")))
        parents = routes_from(view["position"], lambda p: p not in self.exit_at and self.passable(p))
        candidates = cells.intersection(parents)
        if not candidates:
            return self._finish(agent, Result(False, "Region unreachable", dict(reason="unreachable")))
        # Stable central arrival, with deterministic fallback if occupied or disconnected.
        cx = sum(p[0] for p in cells) / len(cells)
        cy = sum(p[1] for p in cells) / len(cells)
        arrival = min(candidates, key=lambda p: ((p[0]-cx)**2 + (p[1]-cy)**2, p))
        self.movement = Movement(agent, arrival, deque(path_to(parents, arrival)), view["position"])
        self.activity[agent].state = "Moving"
        self.activity[agent].destination = arrival
        return self.continue_move(view)

    def _start_agent(self, agent, target, view):
        if target == agent or target not in self.profiles or target in self.escaped:
            return self._finish(agent, Result(False, "That person is unavailable.",
                                              dict(status="failed", reason="invalid_target")))
        radius = self.profiles[agent].get("hearing_radius", self.config["hearing_radius"])
        position = self.positions[target]
        reachable = routes_from(view["position"], lambda p: p not in self.exit_at and self.passable(p))
        candidates = [p for p in reachable if p != position and perception.in_radius(p, position, radius)
                      and line_of_sight(p, position, self.opaque)]
        candidates = [p for p in candidates if not any(owner != agent and reserved == p
                                                       for owner, reserved in self.reservations.values())]
        if not candidates:
            return self._finish(agent, Result(False, f"Cannot reach {self.profiles[target]['name']}.",
                                              dict(status="failed", reason="target_unreachable", target=target)))
        arrival = min(candidates, key=lambda p: (len(reachable[p]), p))
        self.movement = Movement(agent, arrival, deque(path_to(reachable, arrival)), view["position"],
                                 goal=target, target_agent=target)
        self.activity[agent].state = "Moving"
        self.activity[agent].destination = arrival
        self.activity_event("movement_started", agent, target,
                            f"{self.profiles[agent]['name']} is approaching {self.profiles[target]['name']}.")
        return self.continue_move(view)

    def _start_move(self, agent, target, view, authoritative=False):
        if not (isinstance(target, (tuple, list)) and len(target) == 2 and all(type(v) is int for v in target)):
            return self._finish(agent, Result(False, "Expected a grid coordinate"))
        target = tuple(target)
        if authoritative:
            allowed = self._manual_walkable(agent)
            allowed -= set(self.exit_at).difference({target})
            fixture = next((f.id for f in self.map.fixtures.values()
                            if f.pos == target and target not in allowed
                            and f.kind not in {"spawn", "exit"}), None)
        else:
            allowed = self.memory[agent].walkable.difference(view["agents"].values())
            fixture = next((k for k, pos in self.memory[agent].locations.items()
                            if pos == target and target not in self.memory[agent].walkable), None)
        # A fixture tile is solid. Treat a requested fixture as an inspection so
        # the engine walks to a legal approach instead of rejecting the turn.
        if fixture is not None:
            self.movement = Movement(agent, target, deque(), view["position"], inspect_id=fixture,
                                     authoritative=authoritative)
            self.activity[agent].last_action = dict(action="inspect", object_id=fixture)
            return self.continue_move(view)
        path = shortest_path(view["position"], target, allowed.__contains__) if target in allowed else None
        if path is None:
            if authoritative:
                reason, message = "destination_blocked", "That tile is not reachable through open floor and doors."
            elif target not in self.memory[agent].observed_tiles:
                reason, message = "destination_unknown", "You have not observed that destination."
            elif target not in allowed:
                reason, message = "destination_blocked", "That destination is remembered as blocked or visibly occupied."
            else:
                reason = "destination_not_reachable_with_known_map"
                message = "No route connects you to that tile through known clear floor."
            return self._finish(agent, Result(False, message, dict(reason=reason, position=view["position"])))
        if not path:
            data = dict(position=target, target=target, arrived=True, status="arrived")
            return self._finish(agent, Result(True, "Already there", data))
        self.movement = Movement(agent, target, deque(path), view["position"], authoritative=authoritative)
        self.activity[agent].state = "Moving"
        self.activity[agent].destination = target
        return self.continue_move(view)

    def _regions(self, agent, view):
        """Personal exploration regions plus how often a journey there failed."""
        walkable = self.memory[agent].walkable
        regions = exploration.regions(view["position"], walkable.difference(view["agents"].values()),
                                      self.memory[agent].observed_tiles)
        failed = {g["goal"] for g in self.goals[agent] if g.get("outcome") != "arrived"}
        for region in regions:
            region["attempts"] = sum(1 for g in self.goals[agent] if g["goal"] == region["id"])
            region["failed_before"] = region["id"] in failed
        return regions

    def _record_goal(self, agent, goal, outcome, position):
        if goal:
            self.goals[agent].append(dict(goal=goal, outcome=outcome, tick=self.tick,
                                         position=list(position)))

    def _start_explore(self, agent, region_id, view):
        if not isinstance(region_id, str) or not 1 <= len(region_id) <= 40:
            return self._finish(agent, Result(False, "Expected an exploration region identifier.",
                                              dict(reason="region_invalid", position=view["position"])))
        regions = self._regions(agent, view)
        match = next((region for region in regions if region["id"] == region_id), None)
        if match is None:
            self._record_goal(agent, region_id, "region_unknown", view["position"])
            return self._finish(agent, Result(False, f"Exploration region {region_id!r} is not available.",
                                              dict(reason="region_unknown", position=view["position"],
                                                   regions=[region["id"] for region in regions])))
        allowed = self.memory[agent].walkable.difference(view["agents"].values())
        parents, _ = routes_with_depth(view["position"], allowed.__contains__)
        path = path_to(parents, tuple(match["at"]))
        if not path:
            self._record_goal(agent, region_id, "arrived", view["position"])
            return self._finish(agent, Result(True, "Already at that region's frontier.",
                                              dict(reason="region_arrived", position=view["position"],
                                                   region=region_id, arrived=True, status="arrived",
                                                   outcome="arrived", goal=region_id)))
        self.movement = Movement(agent, tuple(match["at"]), deque(path), view["position"], goal=region_id)
        self.activity[agent].state = "Moving"
        self.activity[agent].destination = tuple(match["at"])
        return self.continue_move(view)

    def _replan(self, move, view):
        """Bounded reroute to the same goal after a step became impassable."""
        if move.replans >= MAX_ROUTE_REPLANS:
            return False
        agent = move.agent
        if move.authoritative:
            allowed = self._manual_walkable(agent)
            allowed -= set(self.exit_at).difference({move.target})
        elif self.activity[agent].last_action.get("action") == "move":
            allowed = {p for p in self.map.rooms if p not in self.exit_at and self.passable(p)}
        else:
            allowed = self.memory[agent].walkable.difference(view["agents"].values())
        target = move.target
        if target not in allowed and move.goal:
            match = next((region for region in self._regions(agent, view) if region["id"] == move.goal), None)
            target = tuple(match["at"]) if match else None
        path = shortest_path(view["position"], target, allowed.__contains__) if target in allowed else None
        if not path:
            return False
        move.replans += 1
        move.target = target
        move.steps = deque(path)
        self.activity[agent].destination = target
        return True

    def _complete_inspection(self, move, view):
        self.movement = None
        action = self.activity[move.agent].last_action
        result = self._apply(move.agent, action, view)
        if move.inspect_id in self.reservations and self.reservations[move.inspect_id] == move.agent:
            del self.reservations[move.inspect_id]
            self.activity_event("interaction_completed" if result.ok else "interaction_failed", move.agent,
                                move.inspect_id, f"{self.profiles[move.agent]['name']} finished using {self.objects[move.inspect_id]['name']}.")
        if action.get("action") == "investigate" and action["target"] in self.doors and result.ok:
            key = action["target"]
            if self.doors[key] != Door.LOCKED:
                self._set_door(key, Door.OPEN)
                exit_pos = next(p for p, door in self.exit_at.items() if door == key)
                path = shortest_path(view["position"], exit_pos, self.passable)
                if path:
                    self.movement = Movement(move.agent, exit_pos, deque(path), view["position"])
                    return self.continue_move(view)
        return self._finish(move.agent, result)

    def _plan_inspection(self, move, view):
        """Install a shortest legal approach, or return the final result."""
        agent = move.agent
        if any(obj["id"] == move.inspect_id and obj["near"] for obj in view["objects"]):
            return self._complete_inspection(move, view)

        if move.steps:
            move.replans += 1
        if move.replans > MAX_INSPECTION_REPLANS:
            failure = "The route to this fixture kept becoming blocked."
        else:
            fixture = self.memory[agent].locations.get(move.inspect_id)
            if fixture is None and move.authoritative:
                fixture = self.map.fixtures[move.inspect_id].pos
            if fixture is None:
                failure = "That fixture has not been discovered."
            else:
                radius = perception.vision_radius(self, agent)
                approaches = {p for p in (fixture, *neighbors(fixture))
                              if perception.in_radius(p, fixture, radius) and line_of_sight(p, fixture, self.opaque)}
                # Crossing an exit ends the agent's participation. Keep inspection routes inside.
                reachable = routes_from(view["position"], lambda p: p not in self.exit_at and self.passable(p))
                # BFS visits in increasing path length, including when two approaches tie.
                target = next((p for p in reachable if p in approaches and p != view["position"]), None)
                if target is not None:
                    move.target = target
                    move.steps = deque(path_to(reachable, target))
                    self.activity[agent].state = "Moving"
                    self.activity[agent].destination = target
                    return None
                failure = "No legal inspection position is reachable."

        self.movement = None
        if move.inspect_id in self.reservations and self.reservations[move.inspect_id] == agent:
            del self.reservations[move.inspect_id]
        return self._finish(agent, Result(False, failure, dict(reason="inspection_unreachable", position=view["position"])))

    def continue_move(self, before=None):
        move = self.movement
        agent = move.agent
        if before is None:
            before = self.observe(agent)
        if move.target_agent:
            target = move.target_agent
            if target not in self.profiles or target in self.escaped:
                return self._end_move("That person is no longer available.", arrived=False, reason_code="target_unavailable")
            radius = self.profiles[agent].get("hearing_radius", self.config["hearing_radius"])
            target_pos = self.positions[target]
            if (perception.in_radius(self.positions[agent], target_pos, radius)
                    and line_of_sight(self.positions[agent], target_pos, self.opaque)):
                return self._end_move(f"Arrived near {self.profiles[target]['name']}.", arrived=True)
            legal = lambda p: p not in self.exit_at and self.passable(p)
            parents = routes_from(self.positions[agent], legal)
            options = [p for p in parents if p != target_pos and perception.in_radius(p, target_pos, radius)
                       and line_of_sight(p, target_pos, self.opaque)]
            if not options:
                return self._end_move("That person is unreachable.", arrived=False, reason_code="target_unreachable")
            new_target = min(options, key=lambda p: (len(parents[p]), p))
            if new_target != move.target:
                if move.replans >= 3:
                    return self._end_move("The person moved too often to follow safely.", arrived=False,
                                          reason_code="target_tracking_limit")
                move.replans += 1
                move.target = new_target
                move.steps = deque(path_to(parents, new_target))
        if not move.steps or not self.passable(move.steps[0]):
            if move.steps:
                before = self._sense_all()[agent]
            if move.inspect_id is not None:
                result = self._plan_inspection(move, before)
                if result is not None:
                    return result
            elif not self._replan(move, before):
                return self._end_move("The route is blocked.", arrived=False, reason_code="route_blocked")
        step = move.steps[0]
        move.steps.popleft()
        self.positions[agent] = step
        after = self._sense_all()[agent]
        door = self.exit_at.get(step)
        if door and self.door_at.get(before["position"]) == door and self.doors[door] == Door.OPEN:
            self.escaped[agent] = dict(exit=door, cycle=self.cycle, decision=self.tick)
            self.departure_views[agent] = after
            message = f"Escaped through the {door} door."
            for witness in self.profiles:
                if witness not in self.escaped and step in self.visible(witness):
                    self._event(witness, kind="escape", message=f"{agent.title()} left through the {door} door.")
            result = self._end_move(message, arrived=step == move.target, escape=self.escaped[agent])
            self.departure_views[agent]["recent_events"] = deepcopy(list(self.recent[agent]))
            self.activity[agent].state = "Escaped"
            if self.complete:
                self.finished_at = time.monotonic()
                self.scheduler.pause()
                self.log(None, "Cycle complete")
            return result
        if step == move.target:
            if move.inspect_id is not None:
                return self._complete_inspection(move, after)
            return self._end_move("Arrived", arrived=True)
        moving = Result(True, "Moving", dict(position=step, target=move.target, arrived=False,
                                             goal=move.goal, status="moving"))
        if self.activity[agent].last_action.get("action") in {"move", "investigate"}:
            moving.observation.update(status="running", action=self.activity[agent].last_action["action"],
                                      target=self.activity[agent].last_action["target"])
        if move.inspect_id is not None:
            return moving
        # New rooms, fixtures and sightings are learned in place; only a genuine
        # obstruction ends a targeted route, and then only after bounded replanning.
        obstacles = (set(after["tiles"]) - set(after["walkable"])) | set(after["agents"].values())
        if not obstacles.isdisjoint(move.steps):
            if not self._replan(move, after):
                return self._end_move("The route is obstructed.", arrived=False,
                                      reason_code="route_obstructed")
        return moving

    def interrupt_move(self, reason):
        return self._end_move(reason, arrived=False)

    def _end_move(self, reason, arrived, escape=None, reason_code=None):
        move = self.movement
        self.movement = None
        if move.inspect_id in self.reservations and self.reservations[move.inspect_id] == move.agent:
            del self.reservations[move.inspect_id]
            self.activity_event("interaction_interrupted", move.agent, move.inspect_id,
                                f"{self.profiles[move.agent]['name']} stopped using {self.objects[move.inspect_id]['name']}.")
        data = dict(start=move.start, position=self.positions[move.agent], target=move.target, arrived=arrived,
                    status="arrived" if arrived else "interrupted", goal=move.goal,
                    outcome="arrived" if arrived else (reason_code or "interrupted"))
        if not arrived:
            data["reason"] = reason_code or "route_interrupted"
        if escape:
            data.update(status="escaped", **escape)
        self._record_goal(move.agent, move.goal, data["outcome"], self.positions[move.agent])
        return self._finish(move.agent, Result(arrived or escape is not None, reason, data))

    def _finish(self, agent, result):
        activity = self.activity[agent]
        action = activity.last_action
        if action.get("action") in {"move", "investigate"} or "text" in action:
            result.observation.update(action=action["action"], target=action.get("target"),
                                      status=("cancelled" if result.observation.get("reason") == "route_interrupted"
                                              else "completed" if result.ok else "failed"))
            view = self.observe(agent)
            result.observation["observations"] = dict(region=view["room"],
                                                      people=list(view["agents"]),
                                                      fixtures=[o["id"] for o in view["objects"]])
        activity.last_result = deepcopy(result)
        activity.destination = None
        activity.state = "Awaiting decision"
        request = {k: deepcopy(action[k]) for k in ("action", "object_id", "target", "input") if k in action}
        if "reason" in result.observation:
            request["reason"] = result.observation["reason"]
        for key in ("start", "position", "status", "outcome"):
            if key in result.observation:
                request[key] = result.observation[key]
        newly_seen = len(self.memory[agent].observed_tiles) - activity.observed_before
        if newly_seen:
            request["new_tiles"] = newly_seen
        discoveries = [e["object_id"] for e in self.recent[agent] if e["tick"] == self.tick and e["kind"] == "discovery"]
        if discoveries:
            request["discovered"] = discoveries
        self.recent_results[agent].append(dict(tick=self.tick, **request, ok=result.ok, message=result.message))
        if action.get("action") == "move" and result.observation.get("arrived"):
            self.activity_event("movement_completed", agent, action.get("target"),
                                f"{self.profiles[agent]['name']} arrived at {action.get('target')}.")
        if action.get("action") == "investigate":
            self.activity_event("interaction_completed" if result.ok else "interaction_failed", agent,
                                action.get("target"), f"{self.profiles[agent]['name']} {result.message}")
        if action.get("action") != "wait":
            self.log(agent, result.message, action=deepcopy(action), ok=result.ok)
            if action.get("action") != "speak" or not result.ok:
                self._event(agent, kind="action", action=action.get("action"), message=result.message, ok=result.ok)
        self._puzzle_effect(agent, action, result)
        return result

    def _puzzle_effect(self, actor, action, result):
        if action.get("action") == "investigate":
            action = dict(action="interact" if "input" in action else "inspect", object_id=action.get("target"))
        effect = self.puzzle.on_action(actor, action, result)
        if effect and self.puzzle.status in ("failed", "solved"):
            self.cycle_history.append(dict(cycle=self.cycle, decision=self.tick, status=self.puzzle.status,
                                           pattern=self.puzzle.public()["pattern"], placed_by=dict(self.placed_by),
                                           wrong=sorted(self.puzzle.wrong)))
            self.log(actor, f"Terminal {self.puzzle.status}")
        if effect == "unlock":
            self.unlock()
            terminal = self.map.fixtures[self.puzzle.config["id"]]
            for agent in self.profiles.keys() - self.escaped.keys():
                if terminal.pos in self.visible(agent):
                    self._event(agent, kind="terminal", message="The terminal chimes. Both exit locks release.")
        elif effect == "reset":
            self.reset()

    def _place(self, actor, data):
        outcome, message = self.puzzle.place(data)
        feedback = dict(outcome=outcome, **self.puzzle.public())
        attempt = dict(actor=actor, cycle=self.cycle, decision=self.tick, outcome=outcome)
        if outcome != "invalid":
            if "word" in data:
                attempt["word"] = data["word"]
                feedback["word"] = data["word"]
                if outcome == "correct" and actor in self.memory:
                    for slot, letter in self.puzzle.correct.items():
                        self.memory[actor].remember_placement(slot, letter, True, self.tick, self.cycle)
                        self.memory[actor].inspected_slots[slot] = letter
                    self.store.save(actor, self.memory[actor])
            else:
                slot, letter = data["slot"], data["letter"]
                attempt.update(slot=slot, letter=letter)
                feedback.update(slot=slot, letter=letter)
                if outcome in ("incorrect", "correct", "repeat") and actor in self.memory:
                    self.memory[actor].remember_placement(slot, letter, outcome == "correct", self.tick, self.cycle)
                    self.store.save(actor, self.memory[actor])
            if outcome in self.placement_totals:
                self.placement_totals[outcome] += 1
            if outcome == "correct":
                if "word" in data:
                    self.placed_by.update({slot: actor for slot in self.puzzle.correct})
                else:
                    self.placed_by[slot] = actor
        self.attempts.append(attempt)
        if outcome in {"correct", "incorrect"}:
            snapshot = self.puzzle.public()
            for observer in self.profiles.keys() - self.escaped.keys():
                if self.map.fixtures[self.puzzle.config["id"]].pos in self.visible(observer):
                    self._event(observer, kind="terminal_change",
                                message=f"Terminal changed: {snapshot['pattern']} · {snapshot['mistakes_remaining']} mistakes remain.")
            self._sense_all()
        return Result(outcome == "correct", message, feedback)

    def overseer_place(self, slot, letter):
        """Remote test panel. Shares validation, never impersonates an agent or spends its turn."""
        if self.complete:
            return Result(False, "Experiment complete")
        self.scheduler.pause()
        if self.movement:
            self.interrupt_move("Overseer took control")
        result = self._place("overseer", dict(slot=slot, letter=letter))
        if result.observation.get("outcome") == "correct":
            terminal = self.map.fixtures[self.puzzle.config["id"]].pos
            for agent in self.profiles.keys() - self.escaped.keys():
                if terminal in self.visible(agent):
                    self.memory[agent].remember_placement(slot, letter, True, self.tick, self.cycle)
                    self.memory[agent].inspected_slots[slot] = letter
                    self.store.save(agent, self.memory[agent])
        action = dict(action="interact", object_id=self.puzzle.config["id"])
        self.log("overseer", result.message)
        self._puzzle_effect("overseer", action, result)
        return result

    def move_overseer(self, dx, dy):
        target = (self.overseer_position[0] + dx, self.overseer_position[1] + dy)
        if not self.map.floor(target) or self.blocked_door(target) or self.occupied(target):
            return False
        self.overseer_position = target
        self._sense_all()
        return True

    def overseer_speak(self, message, target=None):
        """Speak through normal hearing; this never exposes administrative state."""
        if not isinstance(message, str) or not message.strip() or len(message) > 400:
            return Result(False, "Enter a message of 1–400 characters.")
        listeners = [a for a in self.profiles if a not in self.escaped
                     and perception.in_radius(self.positions[a], self.overseer_position,
                                              self.profiles[a].get("hearing_radius", self.config["hearing_radius"]))
                     and line_of_sight(self.positions[a], self.overseer_position, self.opaque)]
        if target is not None:
            if target not in listeners:
                return Result(False, "That agent cannot hear the Overseer.")
            listeners = [target]
        self.tick += 1
        event = dict(kind="speech", speaker="overseer", message=message.strip(), tick=self.tick, cycle=self.cycle)
        self.conversation.append(dict(**event, listeners=listeners))
        self.activity_event("speech", "overseer", ",".join(listeners) or None,
                            f"Overseer spoke to {', '.join(self.profiles[a]['name'] for a in listeners) or 'no one'}.")
        for agent in listeners:
            self.recent[agent].append(event.copy())
            self.memory[agent].hear(event)
            self.store.save(agent, self.memory[agent])
        return Result(True, "Message delivered." if listeners else "No agents heard the message.", dict(message=message.strip(), listeners=listeners))

    def _apply(self, agent, action, view):
        if action.get("action") == "investigate":
            key = action["target"]
            action = dict(action="interact" if "input" in action else "inspect", object_id=key,
                          **({"input": action["input"]} if "input" in action else {}))
        verb = action.get("action")
        if verb in ("inspect", "interact"):
            key = action.get("object_id")
            obj = next((o for o in view["objects"] if o["id"] == key), None)
            if obj is None:
                return Result(False, "That fixture is not visible.", dict(reason="target_not_visible"))
            if not obj["near"]:
                return Result(False, "Move within one cardinal step of that fixture.", dict(reason="target_out_of_range"))
            source = self.objects[key]
            info = dict(id=key, name=source["name"], description=source["description"])
            if obj["kind"] == "terminal":
                if verb == "interact":
                    data = action["input"] if action.keys() == {"action", "object_id", "input"} else None
                    return self._place(agent, data)
                info.update(self.puzzle.public())
                self.memory[agent].inspected_slots.update(info["correct"])
                self.store.save(agent, self.memory[agent])
            elif "input" in action:
                return Result(False, "This fixture does not accept letter input.")
            elif key in self.doors:
                state = self.doors[key]
                if verb == "interact":
                    if state == Door.LOCKED:
                        return Result(False, "Door is locked", dict(id=key, state=state.value))
                    if self.occupied(self.map.fixtures[key].pos):
                        return Result(False, "Doorway occupied")
                    self._set_door(key, Door.CLOSED if state == Door.OPEN else Door.OPEN)
                info["state"] = self.doors[key].value
            else:
                info.update({k: source[k] for k in ("content", "clue") if k in source})
                if "content" in info:
                    self.memory[agent].read(info, self.tick, self.cycle)
                    self.store.save(agent, self.memory[agent])
            if verb == "inspect":
                self.memory[agent].inspections[key] = {
                    k: info[k] for k in ("state", "pattern", "mistakes_remaining") if k in info}
                self.store.save(agent, self.memory[agent])
            message = info["name"] + (" / " + info["state"] if "state" in info else "")
            return Result(True, message, info)
        if verb == "speak" and isinstance(action.get("message"), str) and action["message"].strip():
            message = action["message"].strip()
            target = action.get("target")
            event = dict(kind="speech", speaker=agent, message=message, tick=self.tick, cycle=self.cycle)
            if target:
                event["target"] = target
            heard = [a for a in self.profiles if a != agent and a not in self.escaped and perception.can_hear(self, a, agent)]
            if target == "overseer":
                heard.append("overseer")
            self.conversation.append(dict(**event, listeners=heard))
            recipients = ", ".join(self.profiles[a]["name"] if a in self.profiles else "the Overseer"
                                   for a in heard)
            self.activity_event("speech", agent, ",".join(heard) or None,
                                f"{self.profiles[agent]['name']} spoke to {recipients or 'no one'}.")
            for a in [agent, *(a for a in heard if a in self.profiles)]:
                self.recent[a].append(event.copy())
            self.memory[agent].said.append(dict(message=message[:400], tick=self.tick, cycle=self.cycle))
            self.store.save(agent, self.memory[agent])
            for a in heard:
                if a not in self.profiles:
                    continue
                self.memory[a].hear(event)
                self.store.save(a, self.memory[a])
            return Result(True, message, dict(message=message))
        if verb == "wait":
            return Result(True, "Waiting")
        return Result(False, "Unknown or malformed action")
