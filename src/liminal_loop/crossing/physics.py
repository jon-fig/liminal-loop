"""Lightweight deterministic platform physics for The Crossing.

No external physics dependency. Fixed timestep (see constants.DT).
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .constants import (
    AGENT_HEIGHT,
    AGENT_WIDTH,
    GRAVITY,
    JUMP_VELOCITY,
    MAX_FALL_SPEED,
    MOVE_SPEED,
)
from .level import Level, Rect


@dataclass
class AgentBody:
    """Physical state of one agent. Position is top-left in world pixels."""

    id: str
    name: str = ""
    color: str = "#ffffff"
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    width: float = AGENT_WIDTH
    height: float = AGENT_HEIGHT
    grounded: bool = False
    facing: int = 1  # 1 right, -1 left
    # Input state for the current/next tick.
    input_left: bool = False
    input_right: bool = False
    input_jump: bool = False
    # Latched jump request consumed during step.
    jump_requested: bool = False
    # Status flags.
    exited: bool = False
    out_of_bounds: bool = False
    active: bool = True
    # Last grounded position (top-left) for diagnostics/failure records.
    last_grounded_position: Optional[Tuple[float, float]] = None

    @property
    def position(self) -> Tuple[float, float]:
        return (self.x, self.y)

    @property
    def pos(self) -> Tuple[float, float]:
        return (self.x, self.y)

    @property
    def velocity(self) -> Tuple[float, float]:
        return (self.vx, self.vy)

    @property
    def rect(self) -> Tuple[float, float, float, float]:
        return (self.x, self.y, self.width, self.height)

    def aabb(self):
        return (self.x, self.y, self.x + self.width, self.y + self.height)


def rects_collide(a: Tuple[float, float, float, float], b: Rect) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def solids_list(level: Level) -> List[Rect]:
    return list(level.solids)


def on_ground(body: AgentBody, solids: List[Rect]) -> bool:
    """True if a 1px downward probe collides with a solid."""
    probe = (body.x, body.y + 1.0, body.width, body.height)
    for s in solids:
        if rects_collide(probe, s):
            return True
    return False


def resolve_horizontal(body: AgentBody, solids: List[Rect], dx: float) -> None:
    if dx == 0:
        return
    body.x += dx
    for s in solids:
        if rects_collide(body.rect, s):
            sx, sy, sw, sh = s
            if dx > 0:
                body.x = sx - body.width
            elif dx < 0:
                body.x = sx + sw
            body.vx = 0.0


def resolve_vertical(body: AgentBody, solids: List[Rect], dy: float) -> None:
    body.y += dy
    for s in solids:
        if rects_collide(body.rect, s):
            sx, sy, sw, sh = s
            if dy > 0:
                body.y = sy - body.height
                body.vy = 0.0
                body.grounded = True
            elif dy < 0:
                body.y = sy + sh
                body.vy = 0.0


def step_body(body: AgentBody, level: Level, dt: float, solids: List[Rect] | None = None) -> None:
    """Advance one body by dt seconds with collision resolution."""
    if not body.active or body.exited or body.out_of_bounds:
        return
    if solids is None:
        solids = solids_list(level)

    # Horizontal input -> velocity.
    if body.input_left and not body.input_right:
        body.vx = -MOVE_SPEED
        body.facing = -1
    elif body.input_right and not body.input_left:
        body.vx = MOVE_SPEED
        body.facing = 1
    else:
        body.vx = 0.0

    # Gravity.
    body.vy += GRAVITY * dt
    if body.vy > MAX_FALL_SPEED:
        body.vy = MAX_FALL_SPEED

    # Jump (consumed once).
    if body.jump_requested and body.grounded:
        body.vy = JUMP_VELOCITY
        body.grounded = False
        body.jump_requested = False
    elif body.jump_requested:
        # Prevent buffered unintended jumps: discard if not grounded.
        body.jump_requested = False

    # Sub-stepping to avoid tunneling at high speeds.
    steps = 1
    disp = max(abs(body.vx * dt), abs(body.vy * dt))
    if disp > 8.0:
        steps = int(disp // 8.0) + 1
        if steps > 10:
            steps = 10
    sub_dt = dt / steps

    for _ in range(steps):
        # X
        dx = body.vx * sub_dt
        resolve_horizontal(body, solids, dx)
        # Y
        body.grounded = False
        dy = body.vy * sub_dt
        resolve_vertical(body, solids, dy)
        # Support check: if not collided but resting on solid.
        if body.vy >= 0 and not body.grounded:
            if on_ground(body, solids):
                body.grounded = True
                if body.vy > 0:
                    body.vy = 0.0

    # Track last grounded position.
    if body.grounded:
        body.last_grounded_position = (body.x, body.y)

    # Out-of-bounds check.
    if body.y + body.height > level.fall_boundary:
        body.out_of_bounds = True
        body.active = False


def step_all(bodies: List[AgentBody], level: Level, dt: float | None = None, solids=None) -> None:
    if dt is None:
        dt = 1.0 / 60.0
    if solids is None:
        solids = solids_list(level)
    for body in bodies:
        step_body(body, level, dt, solids)


def reset_body(body: AgentBody, spawn: Tuple[float, float]) -> None:
    body.x, body.y = spawn
    body.vx = 0.0
    body.vy = 0.0
    body.grounded = False
    body.exited = False
    body.out_of_bounds = False
    body.active = True
    body.input_left = False
    body.input_right = False
    body.input_jump = False
    body.jump_requested = False
    body.last_grounded_position = spawn
    # Determine initial grounded.
    pass