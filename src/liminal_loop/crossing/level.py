"""Data-driven level definitions for The Crossing."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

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
    description: str = ""
    world_width: float = WORLD_WIDTH
    world_height: float = WORLD_HEIGHT
    solids: List[Rect] = field(default_factory=list)
    platforms: List[Rect] = field(default_factory=list)
    start_terrain: List[Rect] = field(default_factory=list)
    destination_terrain: List[Rect] = field(default_factory=list)
    spawns: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    overseer_spawn: Optional[Tuple[float, float]] = None
    pressure_plates: List[Dict[str, Any]] = field(default_factory=list)
    doors: List[Dict[str, Any]] = field(default_factory=list)
    release_mechanisms: List[Dict[str, Any]] = field(default_factory=list)
    mechanisms: List[Dict[str, Any]] = field(default_factory=list)
    supported_participation_modes: List[str] = field(default_factory=lambda: ["spectator", "solo", "cooperative"])
    participation_modes: Optional[List[str]] = None
    exit_region: Rect = (0.0, 0.0, 0.0, 0.0)
    fall_boundary: float = 620.0
    pit_bounds: Tuple[float, float] = (0.0, 0.0)
    # Optional camera configuration.
    camera: Optional[Dict[str, Any]] = None
    camera_config: Optional[Dict[str, Any]] = None
    # Progression ordering (1-based).
    progression: Optional[int] = None
    progression_order: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.camera is None and self.camera_config is not None:
            self.camera = self.camera_config
        if self.camera_config is None and self.camera is not None:
            self.camera_config = self.camera
        if self.progression is None and self.progression_order is not None:
            self.progression = self.progression_order
        if self.progression_order is None and self.progression is not None:
            self.progression_order = self.progression
        if self.participation_modes is None:
            self.participation_modes = list(self.supported_participation_modes)
        else:
            self.supported_participation_modes = list(self.participation_modes)
        if not self.mechanisms:
            self.mechanisms = (list(self.pressure_plates) + list(self.doors)
                              + list(self.release_mechanisms))
        # Keep Overseer spawn separate; do not inject into spawns (preserves 3-agent spawns).
        if not self.description:
            self.description = self.name


# First Steps level geometry (unchanged).
GROUND_Y = 480.0
TERRAIN_H = 128.0
START_END = 224.0
DEST_START = 736.0

FIRST_STEPS = Level(
    id="first_steps",
    name="First Steps",
    description="Learn to cross two floating platforms to reach the destination.",
    solids=[
        (0.0, GROUND_Y, START_END, TERRAIN_H),
        (288.0, 384.0, 96.0, 24.0),
        (512.0, 320.0, 96.0, 24.0),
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
    overseer_spawn=(128.0, GROUND_Y - AGENT_HEIGHT),
    exit_region=(784.0, GROUND_Y - AGENT_HEIGHT, 64.0, AGENT_HEIGHT),
    fall_boundary=620.0,
    pit_bounds=(START_END, DEST_START),
    progression=1,
    progression_order=1,
)

# The Ascent: progressively higher platforms.
ASCENT_START_END = 224.0
ASCENT_DEST_START = 760.0
ASCENT_GROUND_Y = 480.0
THE_ASCENT = Level(
    id="the_ascent",
    name="The Ascent",
    description="Climb three progressively higher platforms to reach an elevated destination.",
    solids=[
        (0.0, ASCENT_GROUND_Y, ASCENT_START_END, TERRAIN_H),
        (256.0, 384.0, 96.0, 24.0),
        (448.0, 320.0, 96.0, 24.0),
        (640.0, 256.0, 96.0, 24.0),
        (ASCENT_DEST_START, 192.0, WORLD_WIDTH - ASCENT_DEST_START, 528.0),
    ],
    platforms=[
        (256.0, 384.0, 96.0, 24.0),
        (448.0, 320.0, 96.0, 24.0),
        (640.0, 256.0, 96.0, 24.0),
    ],
    start_terrain=[(0.0, ASCENT_GROUND_Y, ASCENT_START_END, TERRAIN_H)],
    destination_terrain=[(ASCENT_DEST_START, 192.0, WORLD_WIDTH - ASCENT_DEST_START, 528.0)],
    spawns={
        "jay": (32.0, ASCENT_GROUND_Y - AGENT_HEIGHT),
        "mark": (64.0, ASCENT_GROUND_Y - AGENT_HEIGHT),
        "stan": (96.0, ASCENT_GROUND_Y - AGENT_HEIGHT),
    },
    overseer_spawn=(128.0, ASCENT_GROUND_Y - AGENT_HEIGHT),
    exit_region=(800.0, 192.0 - AGENT_HEIGHT, 64.0, AGENT_HEIGHT),
    fall_boundary=620.0,
    pit_bounds=(ASCENT_START_END, ASCENT_DEST_START),
    progression=2,
    progression_order=2,
)

# The Detour: requires a leftward movement before continuing right.
DETOUR_DEST_START = 700.0
THE_DETUR_LEVEL = None
THE_DETUR = None
THE_DETUR_PLACEHOLDER = None
THE_DETUR_LEVEL_NAME = "The Detour"
THE_DETUR_LEVEL_ID = "the_detour"
THE_DETUR = Level(
    id="the_detour",
    name="The Detour",
    description="A platform route that requires a temporary leftward movement to continue.",
    solids=[
        (0.0, GROUND_Y, START_END, TERRAIN_H),
        (288.0, 384.0, 96.0, 24.0),
        (140.0, 320.0, 120.0, 24.0),
        (270.0, 256.0, 96.0, 24.0),
        (400.0, 320.0, 96.0, 24.0),
        (560.0, 384.0, 96.0, 24.0),
        (DETOUR_DEST_START, GROUND_Y, WORLD_WIDTH - DETOUR_DEST_START, TERRAIN_H),
    ],
    platforms=[
        (288.0, 384.0, 96.0, 24.0),
        (140.0, 320.0, 120.0, 24.0),
        (270.0, 256.0, 96.0, 24.0),
        (400.0, 320.0, 96.0, 24.0),
        (560.0, 384.0, 96.0, 24.0),
    ],
    start_terrain=[(0.0, GROUND_Y, START_END, TERRAIN_H)],
    destination_terrain=[(DETOUR_DEST_START, GROUND_Y, WORLD_WIDTH - DETOUR_DEST_START, TERRAIN_H)],
    spawns={
        "jay": (32.0, GROUND_Y - AGENT_HEIGHT),
        "mark": (64.0, GROUND_Y - AGENT_HEIGHT),
        "stan": (96.0, GROUND_Y - AGENT_HEIGHT),
    },
    overseer_spawn=(128.0, GROUND_Y - AGENT_HEIGHT),
    exit_region=(760.0, GROUND_Y - AGENT_HEIGHT, 64.0, AGENT_HEIGHT),
    fall_boundary=620.0,
    pit_bounds=(START_END, DETOUR_DEST_START),
    progression=3,
    progression_order=3,
)
# Remove accidental aliases that are not levels.
del THE_DETUR_LEVEL, THE_DETUR_PLACEHOLDER

# Back-compat aliases for the misspelled/alternate constant names.
THE_DETUR = THE_DETUR  # keep correct spelling alias below
THE_DETUR_LEVEL = THE_DETUR


def validate_level(level: Level) -> None:
    """Structural validation for a Crossing level."""
    if not isinstance(level, Level):
        raise ValueError("level must be a Level instance")
    if not level.id or not isinstance(level.id, str):
        raise ValueError("Level requires a non-empty string id")
    if not level.name or not isinstance(level.name, str):
        raise ValueError("Level requires a non-empty string name")
    if not level.scenario:
        raise ValueError("Level requires a scenario")
    if level.world_width <= 0 or level.world_height <= 0:
        raise ValueError("Invalid world dimensions")
    if not level.spawns:
        raise ValueError("Level requires spawns")
    for agent in ("jay", "mark", "stan"):
        if agent not in level.spawns:
            raise ValueError(f"Level missing required participant spawn: {agent}")
    if level.overseer_spawn is not None:
        pos = level.overseer_spawn
        if not isinstance(pos, (tuple, list)) or len(pos) != 2:
            raise ValueError("Invalid overseer spawn")
        x, y = pos
        if not (0 <= x <= level.world_width - AGENT_WIDTH and 0 <= y <= level.world_height - AGENT_HEIGHT):
            raise ValueError("Invalid overseer spawn")
        body_rect = (float(x), float(y), float(AGENT_WIDTH), float(AGENT_HEIGHT))
        for rect in level.solids:
            if _rects_overlap(body_rect, rect):
                raise ValueError("Overseer spawn embedded in solid terrain")
    if "overseer" in level.spawns:
        pos = level.spawns["overseer"]
        if not isinstance(pos, (tuple, list)) or len(pos) != 2:
            raise ValueError("Invalid spawn for overseer")
        x, y = pos
        if not (0 <= x <= level.world_width - AGENT_WIDTH and 0 <= y <= level.world_height - AGENT_HEIGHT):
            raise ValueError("Invalid spawn for overseer")
        body_rect = (float(x), float(y), float(AGENT_WIDTH), float(AGENT_HEIGHT))
        for rect in level.solids:
            if _rects_overlap(body_rect, rect):
                raise ValueError("Spawn for overseer embedded in solid terrain")
    for agent, pos in level.spawns.items():
        if not isinstance(pos, (tuple, list)) or len(pos) != 2:
            raise ValueError(f"Invalid spawn for {agent}")
        x, y = pos
        if not (0 <= x <= level.world_width - AGENT_WIDTH and 0 <= y <= level.world_height - AGENT_HEIGHT):
            raise ValueError(f"Invalid spawn for {agent}")
        body_rect = (float(x), float(y), float(AGENT_WIDTH), float(AGENT_HEIGHT))
        for rect in level.solids:
            if _rects_overlap(body_rect, rect):
                raise ValueError(f"Spawn for {agent} embedded in solid terrain")
    for mech_list in (level.pressure_plates, level.doors, level.release_mechanisms):
        for mech in mech_list:
            rect = mech.get("rect") if isinstance(mech, dict) else None
            if rect is not None and not _valid_rect(rect, level.world_width, level.world_height):
                raise ValueError("Invalid mechanism rectangle")
    if level.fall_boundary <= 0 or level.fall_boundary >= level.world_height:
        raise ValueError("Fall boundary must be within world")
    for rect in list(level.solids) + list(level.platforms) + list(level.start_terrain) + list(level.destination_terrain):
        if not _valid_rect(rect, level.world_width, level.world_height):
            raise ValueError("Invalid terrain or platform rectangle")
    if not isinstance(level.exit_region, (tuple, list)) or len(level.exit_region) != 4:
        raise ValueError("Invalid exit region")
    ex, ey, ew, eh = level.exit_region
    if ew <= 0 or eh <= 0:
        raise ValueError("Invalid exit region")
    if not (0 <= ex <= level.world_width - ew and 0 <= ey <= level.world_height - eh):
        raise ValueError("Invalid exit region")
    if not (isinstance(level.pit_bounds, (tuple, list)) and len(level.pit_bounds) == 2):
        raise ValueError("Invalid pit bounds")
    if level.progression is not None:
        if not isinstance(level.progression, int) or level.progression < 1:
            raise ValueError("Invalid progression order")
    if level.progression_order is not None and level.progression_order != level.progression:
        raise ValueError("Inconsistent progression order")


def _rects_overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def _valid_rect(rect, world_width, world_height):
    if not isinstance(rect, (tuple, list)) or len(rect) != 4:
        return False
    x, y, w, h = rect
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in rect):
        return False
    if w <= 0 or h <= 0:
        return False
    if x < 0 or y < 0:
        return False
    if x + w > world_width + 1e-9 or y + h > world_height + 1e-9:
        return False
    return True


# Registry.
LEVEL_REGISTRY = {
    "first_steps": FIRST_STEPS,
    "the_ascent": THE_ASCENT,
    "the_detour": THE_DETUR,
}
LEVELS = LEVEL_REGISTRY


def _validate_registry():
    ids = list(LEVEL_REGISTRY.keys())
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate level identifiers")
    progressions = []
    for level in LEVEL_REGISTRY.values():
        validate_level(level)
        if level.progression is not None:
            progressions.append(level.progression)
    if len(progressions) != len(set(progressions)):
        raise ValueError("Inconsistent progression order")


_validate_registry()


def level_ids():
    return list(LEVEL_REGISTRY.keys())


def list_levels():
    return sorted(LEVEL_REGISTRY.values(), key=lambda l: (l.progression or 999, l.id))


def get_level(level_id):
    if level_id not in LEVEL_REGISTRY:
        raise ValueError(f"Unknown level: {level_id}")
    return LEVEL_REGISTRY[level_id]


def load_level(level_id: str = "first_steps") -> Level:
    if level_id not in LEVEL_REGISTRY:
        raise ValueError(f"Unknown level: {level_id}")
    import copy
    level = copy.deepcopy(LEVEL_REGISTRY[level_id])
    validate_level(level)
    return level


# Correct constant name aliases.
THE_DETOUR = THE_DETUR
THE_ASCENT_LEVEL = THE_ASCENT
THE_DETUR_LEVEL = THE_DETUR

# Compatibility alias expected by some tests/docs.
THE_DETUR = THE_DETUR


# Common Ground: cooperative mechanism level.
COMMON_GROUND_GROUND_Y = 480.0
COMMON_GROUND = Level(
    id="common_ground",
    name="Common Ground",
    description="Cooperative level with a pressure plate, door and release mechanism.",
    world_width=WORLD_WIDTH,
    world_height=WORLD_HEIGHT,
    solids=[
        (0.0, COMMON_GROUND_GROUND_Y, WORLD_WIDTH, TERRAIN_H),
    ],
    platforms=[],
    start_terrain=[(0.0, COMMON_GROUND_GROUND_Y, WORLD_WIDTH, TERRAIN_H)],
    destination_terrain=[(760.0, COMMON_GROUND_GROUND_Y, 200.0, TERRAIN_H)],
    spawns={
        "jay": (32.0, COMMON_GROUND_GROUND_Y - AGENT_HEIGHT),
        "mark": (64.0, COMMON_GROUND_GROUND_Y - AGENT_HEIGHT),
        "stan": (96.0, COMMON_GROUND_GROUND_Y - AGENT_HEIGHT),
    },
    overseer_spawn=(128.0, COMMON_GROUND_GROUND_Y - AGENT_HEIGHT),
    exit_region=(800.0, COMMON_GROUND_GROUND_Y - AGENT_HEIGHT, 64.0, AGENT_HEIGHT),
    fall_boundary=620.0,
    pit_bounds=(0.0, WORLD_WIDTH),
    progression=4,
    progression_order=4,
    pressure_plates=[{"id": "common_ground_plate", "rect": (200.0, COMMON_GROUND_GROUND_Y - 16.0, 40.0, 16.0)}],
    doors=[{"id": "common_ground_door", "rect": (420.0, 320.0, 24.0, 160.0),
            "controlled_by": "common_ground_plate", "release": "common_ground_release"}],
    release_mechanisms=[{"id": "common_ground_release", "rect": (620.0, COMMON_GROUND_GROUND_Y - 16.0, 40.0, 16.0),
                         "controls": "common_ground_door"}],
    supported_participation_modes=["spectator", "cooperative"],
)


# Register Common Ground after definition.
LEVEL_REGISTRY["common_ground"] = COMMON_GROUND
LEVELS = LEVEL_REGISTRY
_validate_registry()
