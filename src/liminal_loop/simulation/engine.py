"""Authoritative simulation. Only the scheduler calls controllers."""
import json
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

    @property
    def notes(self):
        return {a: memory.documents for a, memory in self.memory.items()}

    def log(self, agent, event, **data):
        self.events.append(dict(tick=self.tick, cycle=self.cycle, agent=agent, event=event, **data))

    def activity_event(self, kind, actor=None, target=None, summary=None):
        """Append a bounded, deterministic world activity record."""
        self._activity_id += 1
        observers = [agent for agent in self.profiles if agent in self.positions and agent not in self.escaped
                     and actor in self.positions and self.positions[actor] in self.visible(agent)]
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

    def occupied(self, p):
        return any(pos == p and agent not in self.escaped for agent, pos in self.positions.items())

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
        view["nearby_agents"] = [dict(id=other, name=self.profiles[other]["name"],
                                      activity=self._agent_activity(other),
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

    def act(self, agent, action):
        """Run one submitted action to completion, using the same path as timed play."""
        if self.movement:
            if isinstance(action, dict) and action.get("action") == "speak" and agent != self.movement.agent:
                return self._busy_speech(agent, action)
            return Result(False, "Movement in progress")
        if isinstance(agent, str) and agent in self.profiles and agent not in self.escaped:
            self.scheduler.cancel_request()
        result = self.start_action(agent, action)
        while self.movement:
            result = self.continue_move()
        return result

    def start_action(self, agent, action):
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
            if target == agent or target not in self.profiles:
                return self._finish(agent, Result(False, "Invalid recipient.", dict(status="failed", reason="invalid_recipient")))
            if target in self.escaped:
                return self._finish(agent, Result(False, "Recipient is unavailable.", dict(status="failed", reason="recipient_unavailable")))
            if not perception.can_hear(self, target, agent):
                return self._finish(agent, Result(False, "Listener out of range", dict(reason="out_of_range")))
            return self._finish(agent, self._apply(agent, dict(action="speak", message=action["text"]), view))
        if action.get("action") == "move_to":
            return self._start_move(agent, action.get("target"), view)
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
        if target == agent or target not in self.profiles:
            return Result(False, "Invalid recipient.", dict(status="failed", reason="invalid_recipient"))
        if target in self.escaped:
            return Result(False, "Recipient is unavailable.", dict(status="failed", reason="recipient_unavailable"))
        if not perception.can_hear(self, target, agent):
            return Result(False, "Listener out of range", dict(status="failed", reason="out_of_range"))
        result = self._apply(agent, dict(action="speak", message=action["text"]), self.observe(agent))
        result.observation.update(action="speak", target=target, status="completed")
        return result

    def _start_region(self, agent, target, view):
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

    def _start_move(self, agent, target, view):
        if not (isinstance(target, (tuple, list)) and len(target) == 2 and all(type(v) is int for v in target)):
            return self._finish(agent, Result(False, "Expected a grid coordinate"))
        target = tuple(target)
        # A fixture tile is solid. Treat a requested fixture as an inspection so
        # the engine walks to a legal approach instead of rejecting the turn.
        fixture = next((k for k, pos in self.memory[agent].locations.items()
                        if pos == target and target not in self.memory[agent].walkable), None)
        if fixture is not None:
            self.movement = Movement(agent, target, deque(), view["position"], inspect_id=fixture)
            self.activity[agent].last_action = dict(action="inspect", object_id=fixture)
            return self.continue_move(view)
        allowed = self.memory[agent].walkable.difference(view["agents"].values())
        path = shortest_path(view["position"], target, allowed.__contains__) if target in allowed else None
        if path is None:
            if target not in self.memory[agent].observed_tiles:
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
        self.movement = Movement(agent, target, deque(path), view["position"])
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
        allowed = self.memory[agent].walkable.difference(view["agents"].values())
        if self.activity[agent].last_action.get("action") == "move":
            allowed = {p for p in self.map.rooms if p not in self.exit_at and self.passable(p)}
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
            fixture = self.memory[agent].locations[move.inspect_id]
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
            slot, letter = data["slot"], data["letter"]
            attempt.update(slot=slot, letter=letter)
            feedback.update(slot=slot, letter=letter)
            if outcome in ("incorrect", "correct", "repeat") and actor in self.memory:
                self.memory[actor].remember_placement(slot, letter, outcome == "correct", self.tick, self.cycle)
                self.store.save(actor, self.memory[actor])
            if outcome in self.placement_totals:
                self.placement_totals[outcome] += 1
            if outcome == "correct":
                self.placed_by[slot] = actor
        self.attempts.append(attempt)
        return Result(outcome == "correct", message, feedback)

    def overseer_place(self, slot, letter):
        """Remote test panel. Shares validation, never impersonates an agent or spends its turn."""
        if self.complete:
            return Result(False, "Experiment complete")
        self.scheduler.pause()
        if self.movement:
            self.interrupt_move("Overseer took control")
        result = self._place("overseer", dict(slot=slot, letter=letter))
        action = dict(action="interact", object_id=self.puzzle.config["id"])
        self.log("overseer", result.message)
        self._puzzle_effect("overseer", action, result)
        return result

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
            event = dict(kind="speech", speaker=agent, message=message, tick=self.tick, cycle=self.cycle)
            heard = [a for a in self.profiles if a != agent and a not in self.escaped and perception.can_hear(self, a, agent)]
            self.conversation.append(dict(**event, listeners=heard))
            self.activity_event("speech", agent, ",".join(heard) or None,
                                f"{self.profiles[agent]['name']} spoke to {', '.join(self.profiles[a]['name'] for a in heard) or 'no one'}.")
            for a in [agent, *heard]:
                self.recent[a].append(event.copy())
            self.memory[agent].said.append(dict(message=message[:400], tick=self.tick, cycle=self.cycle))
            self.store.save(agent, self.memory[agent])
            for a in heard:
                self.memory[a].hear(event)
                self.store.save(a, self.memory[a])
            return Result(True, message, dict(message=message))
        if verb == "wait":
            return Result(True, "Waiting")
        return Result(False, "Unknown or malformed action")
