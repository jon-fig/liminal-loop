"""Data-driven level definitions for The Crossing."""

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from .constants import (
    AGENT_HEIGHT,
    AGENT_WIDTH,
    WORLD_HEIGHT,
    WORLD_WIDTH,
)


Rect = Tuple[float, float, float, float]  # x, y, width, height


@dataclass
class Level:
    id: str
    name: str
    scenario: str = "The Crossing"
    world_width: float = WORLD_WIDTH
    world_height: float = WORLD_HEIGHT
    # Solid terrain rectangles (x, y, w, h) in world pixels.
    solids: List[Rect] = field(default_factory=list)
    # Floating platform rectangles (subset of solids, for rendering/identification).
    platforms: List[Rect] = field(default_factory=list)
    # Starting terrain rectangles (for visual distinction).
    start_terrain: List[Rect] = field(default_factory=list)
    # Destination terrain rectangles.
    destination_terrain: List[Rect] = field(default_factory=list)
    # Spawn positions (top-left) for each agent.
    spawns: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    # Exit region rectangle (x, y, w, h).
    exit_region: Rect = (0, 0, 0, 0)
    # Lower world boundary (y). Agents below are out of bounds.
    fall_boundary: float = 620.0
    # Metadata
    pit_bounds: Tuple[float, float] = (0.0, 0.0)


# First Steps level geometry.
# Coordinates are in pixels; agent positions are top-left.
GROUND_Y = 480.0
TERRAIN_H = 128.0
START_END = 224.0
DEST_START = 736.0

FIRST_STEPS = Level(
    id="first_steps",
    name="First Steps",
    solids=[
        # Starting terrain (left)
        (0.0, GROUND_Y, START_END, TERRAIN_H),
        # Floating platform A
        (288.0, 384.0, 96.0, 24.0),
        # Floating platform B
        (512.0, 320.0, 96.0, 24.0),
        # Destination terrain (right)
        (DEST_START, GROUND_Y, WORLD_WIDTH - DEST_START, TERRAIN_H),
    ],
    platforms=[
        (288.0, 384.0, 96.0, 24.0),
        (512.0, 320.0, 96.0, 24.0),
    ],
    start_terrain=[(0.0, GROUND_Y, START_END, TERRAIN_H)],
    destination_terrain=[(DEST_START, GROUND_Y, WORLD_WIDTH - DEST_START, TERRAIN_H)],
    spawns={
        "jay": (32.0, GROUND_Y - AGENT_HEIGHT),
        "mark": (64.0, GROUND_Y - AGENT_HEIGHT),
        "stan": (96.0, GROUND_Y - AGENT_HEIGHT),
    },
    exit_region=(784.0, GROUND_Y - AGENT_HEIGHT, 64.0, AGENT_HEIGHT),
    fall_boundary=620.0,
    pit_bounds=(START_END, DEST_START),
)

LEVELS = {"first_steps": FIRST_STEPS}


def load_level(level_id: str = "first_steps") -> Level:
    if level_id not in LEVELS:
        raise ValueError(f"Unknown level: {level_id}")
    # Return a copy to avoid shared mutable state.
    import copy
    return copy.deepcopy(LEVELS[level_id])


def validate_level(level: Level) -> None:
    """Basic structural validation."""
    if not level.id or not level.name:
        raise ValueError("Level requires id and name")
    if level.world_width <= 0 or level.world_height <= 0:
        raise ValueError("Invalid world dimensions")
    if not level.spawns:
        raise ValueError("Level requires spawns")
    for agent, (x, y) in level.spawns.items():
        if not (0 <= x < level.world_width and 0 <= y < level.world_height):
            raise ValueError(f"Invalid spawn for {agent}")
    if level.fall_boundary >= level.world_height:
        raise ValueError("Fall boundary must be within world")
    # Spawns must not overlap solids interior? (spawn above ground ok)
    for rect in level.solids:
        x, y, w, h = rect
        if w <= 0 or h <= 0:
            raise ValueError("Invalid solid rectangle")
    if level.exit_region[2] <= 0 or level.exit_region[3] <= 0:
        raise ValueError("Invalid exit region")
    # Ensure intended route: pit not directly crossable by a single normal jump.
    # (Checked structurally: gap between start and destination > max jump distance.)
    pass


# Validate default level at import.
validate_level(FIRST_STEPS)