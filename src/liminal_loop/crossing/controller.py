"""Controller interface and deterministic offline controller for The Crossing."""

from typing import Any, Dict, Protocol

from .actions import validate_action


class Controller(Protocol):
    def decide(self, observation: Dict[str, Any]) -> Dict[str, Any]: ...


class OfflineController:
    """Geometry-aware deterministic controller for First Steps."""

    def decide(self, observation: Dict[str, Any]) -> Dict[str, Any]:
        x = observation["position"][0]
        y = observation["position"][1]
        grounded = observation["grounded"]
        platforms = observation["platforms"]
        exit_region = observation["exit_region"]
        dest_left = observation["destination_terrain"][0][0] if observation["destination_terrain"] else 9999

        # On destination terrain: walk into exit.
        if x >= dest_left - 10:
            target = exit_region[0] + exit_region[2] / 2
            dist = max(1.0, target - x)
            return {"action": "walk", "direction": "right", "distance": min(dist, 120.0)}

        # Launch positions for jumps.
        if grounded:
            if 180 <= x <= 230:
                return {"action": "jump", "direction": "right", "distance": 180.0}
            if 360 <= x <= 395:
                return {"action": "jump", "direction": "right", "distance": 180.0}
            if 560 <= x <= 610:
                return {"action": "jump", "direction": "right", "distance": 180.0}

        # Walk toward next launch position.
        if x < 180:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 230 < x < 360:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 400 < x < 560:
            return {"action": "walk", "direction": "right", "distance": 20.0}
        if 610 < x < 700:
            return {"action": "walk", "direction": "right", "distance": 60.0}

        # Fallback.
        if grounded:
            return {"action": "jump", "direction": "right", "distance": 120.0}
        return {"action": "idle"}


def validated_decision(controller, observation, agent_id, engine):
    action = controller.decide(observation)
    ok, normalized, reason = validate_action(action, agent_id, engine)
    if not ok:
        return None, reason, action
    return normalized, None, action