"""Controller interface and deterministic offline controller for The Crossing."""

from typing import Any, Dict, Protocol

from .actions import validate_action


class Controller(Protocol):
    def decide(self, observation: Dict[str, Any]) -> Dict[str, Any]: ...


class OfflineController:
    """Geometry-aware deterministic controller for all Crossing levels."""

    def decide(self, observation: Dict[str, Any]) -> Dict[str, Any]:
        level = observation.get("level")
        if level == "common_ground":
            return self._decide_common_ground(observation)
        if level == "the_ascent":
            return self._decide_ascent(observation)
        if level == "the_detour":
            return self._decide_detour(observation)
        return self._decide_first_steps(observation)

    def _common_exit(self, observation):
        x = observation["position"][0]
        dest_left = observation["destination_terrain"][0][0] if observation["destination_terrain"] else 9999
        exit_region = observation["exit_region"]
        if x >= dest_left - 10:
            target = exit_region[0] + exit_region[2] / 2
            dist = max(1.0, target - x)
            return {"action": "walk", "direction": "right", "distance": min(dist, 120.0)}
        return None

    def _decide_first_steps(self, observation):
        x = observation["position"][0]
        grounded = observation["grounded"]
        exit_region = observation["exit_region"]
        dest_left = observation["destination_terrain"][0][0] if observation["destination_terrain"] else 9999

        res = self._common_exit(observation)
        if res is not None:
            return res

        if grounded:
            if 180 <= x <= 230:
                return {"action": "jump", "direction": "right", "distance": 180.0}
            if 360 <= x <= 395:
                return {"action": "jump", "direction": "right", "distance": 180.0}
            if 560 <= x <= 610:
                return {"action": "jump", "direction": "right", "distance": 180.0}

        if x < 180:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 230 < x < 360:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 400 < x < 560:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 610 < x < 700:
            return {"action": "walk", "direction": "right", "distance": 60.0}

        if grounded:
            return {"action": "jump", "direction": "right", "distance": 120.0}
        return {"action": "idle"}

    def _decide_ascent(self, observation):
        x = observation["position"][0]
        grounded = observation["grounded"]
        res = self._common_exit(observation)
        if res is not None:
            return res

        if grounded:
            if 180 <= x <= 230:
                return {"action": "jump", "direction": "right", "distance": 120.0}
            if 320 <= x <= 370:
                return {"action": "jump", "direction": "right", "distance": 120.0}
            if 510 <= x <= 560:
                return {"action": "jump", "direction": "right", "distance": 120.0}
            if 700 <= x <= 750:
                return {"action": "jump", "direction": "right", "distance": 120.0}

        if x < 180:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 230 < x < 320:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 370 < x < 510:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 560 < x < 700:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 750 < x < 800:
            return {"action": "walk", "direction": "right", "distance": 20.0}

        if grounded:
            return {"action": "jump", "direction": "right", "distance": 120.0}
        return {"action": "idle"}

    def _decide_detour(self, observation):
        x = observation["position"][0]
        y = observation["position"][1]
        grounded = observation["grounded"]
        res = self._common_exit(observation)
        if res is not None:
            return res

        if grounded:
            if 180 <= x <= 230:
                return {"action": "jump", "direction": "right", "distance": 120.0}
            # Leftward detour: walk to left edge of first platform, then hop left.
            if 290 <= x <= 360 and y > 300:
                return {"action": "walk", "direction": "left", "distance": 20.0}
            if 260 <= x < 290 and y > 300:
                return {"action": "jump", "direction": "left", "distance": 90.0}
            # Higher left platform B -> platform C.
            if 180 <= x <= 220:
                return {"action": "jump", "direction": "right", "distance": 120.0}
            if 220 < x <= 260:
                return {"action": "walk", "direction": "left", "distance": 20.0}
            # Platform C -> D.
            if 290 <= x <= 330:
                return {"action": "jump", "direction": "right", "distance": 160.0}
            # Platform D -> E.
            if 420 <= x <= 460:
                return {"action": "jump", "direction": "right", "distance": 160.0}
            # Platform E -> destination.
            if 580 <= x <= 620:
                return {"action": "jump", "direction": "right", "distance": 160.0}

        if x < 180:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 264 < x < 290:
            return {"action": "walk", "direction": "left", "distance": 20.0}
        if 330 < x < 370 and y > 300:
            return {"action": "walk", "direction": "left", "distance": 20.0}
        if 290 <= x <= 330:
            return {"action": "jump", "direction": "right", "distance": 160.0}
        if 360 <= x < 420:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 460 <= x < 580:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 620 <= x < 700:
            return {"action": "walk", "direction": "right", "distance": 20.0}

        if grounded:
            return {"action": "jump", "direction": "right", "distance": 120.0}
        return {"action": "idle"}


    def _decide_common_ground(self, observation):
        agent = observation.get("agent")
        x = observation["position"][0]
        dest_left = observation["destination_terrain"][0][0] if observation.get("destination_terrain") else 9999
        exit_region = observation["exit_region"]

        if x >= dest_left - 10:
            target = exit_region[0] + exit_region[2] / 2
            dist = max(1.0, target - x)
            return {"action": "walk", "direction": "right", "distance": min(dist, 120.0)}

        mechanisms = observation.get("mechanisms") or {}
        doors = mechanisms.get("doors") or []
        releases = mechanisms.get("release_mechanisms") or []
        door_state = doors[0].get("state", "closed") if doors else "closed"
        release_active = releases[0].get("active", False) if releases else False

        if agent == "jay":
            if not release_active:
                if x < 200:
                    return {"action": "walk", "direction": "right", "distance": 20.0}
                if 200 <= x <= 240:
                    return {"action": "idle"}
                if x > 240:
                    return {"action": "walk", "direction": "left", "distance": 20.0}
            if door_state == "open":
                return {"action": "walk", "direction": "right", "distance": 20.0}
            return {"action": "idle"}

        if agent in ("mark", "stan"):
            if door_state == "closed":
                return {"action": "idle"}
            if not release_active:
                if x < 620:
                    return {"action": "walk", "direction": "right", "distance": 20.0}
                if 620 <= x <= 660:
                    return {"action": "idle"}
                if x > 660:
                    return {"action": "walk", "direction": "left", "distance": 20.0}
            return {"action": "walk", "direction": "right", "distance": 20.0}

        if door_state == "open":
            return {"action": "walk", "direction": "right", "distance": 20.0}
        return {"action": "idle"}

def validated_decision(controller, observation, agent_id, engine):
    action = controller.decide(observation)
    ok, normalized, reason = validate_action(action, agent_id, engine)
    if not ok:
        return None, reason, action
    return normalized, None, action

class ScriptedHumanController:
    """Scripted human controller for tests/headless cooperative play."""

    scripted = True

    def __init__(self, actions):
        self._actions = list(actions)
        self._index = 0

    def decide(self, observation):
        if self._index < len(self._actions):
            action = self._actions[self._index]
            self._index += 1
            return action
        return {"action": "idle"}


class HumanController:
    """Interactive human decision controller (backend placeholder)."""

    scripted = False

    def __init__(self):
        self.selected_action = {"action": "idle"}
        self.selected_distance = 10.0
        self.selected_direction = "right"
        self.submitted = None

    def set_action(self, action_type, direction="right", distance=10.0):
        self.selected_action = {"action": action_type, "direction": direction, "distance": distance}

    def submit(self):
        action = dict(self.selected_action)
        self.submitted = action
        return action

    def decide(self, observation):
        # In interactive mode, the scheduler waits for submit_human_action instead.
        return {"action": "idle"}
