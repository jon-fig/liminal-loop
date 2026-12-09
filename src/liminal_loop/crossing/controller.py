"""Controller interface and deterministic offline controller for The Crossing."""

from typing import Any, Dict, Protocol

from .actions import validate_action


class Controller(Protocol):
    def decide(self, observation: Dict[str, Any]) -> Dict[str, Any]: ...


class OfflineController:
    """Geometry-aware deterministic controller for all Crossing levels."""

    def decide(self, observation: Dict[str, Any]) -> Dict[str, Any]:
        level = observation.get("level")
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


def validated_decision(controller, observation, agent_id, engine):
    action = controller.decide(observation)
    ok, normalized, reason = validate_action(action, agent_id, engine)
    if not ok:
        return None, reason, action
    return normalized, None, action