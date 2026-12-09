"""Centralized, documented constants for The Crossing scenario."""

# Fixed simulation timestep: 60 physics ticks per second.
TICK_RATE = 60
DT = 1.0 / TICK_RATE

# World dimensions in pixels.
WORLD_WIDTH = 960
WORLD_HEIGHT = 720

# Agent body dimensions in pixels.
AGENT_WIDTH = 24
AGENT_HEIGHT = 32

# Movement and physics tuning (pixels and seconds).
MOVE_SPEED = 220.0          # horizontal speed in pixels/second
GRAVITY = 1800.0            # downward acceleration in pixels/second^2
JUMP_VELOCITY = -620.0      # initial vertical velocity on jump (negative = up)
MAX_FALL_SPEED = 900.0      # terminal fall speed
AIR_CONTROL = 1.0           # horizontal control while airborne (1 = full)

# Lower world boundary: an agent whose bottom edge crosses this y is out of bounds.
FALL_BOUNDARY = 620.0

# Action distance limits (world pixels).
MAX_WALK_DISTANCE = 300.0
MAX_JUMP_DISTANCE = 300.0

# Camera / viewport defaults.
VIEWPORT_WIDTH = 640
VIEWPORT_HEIGHT = 480

# Agent identity colors (reused from Registry Annex).
AGENT_COLORS = {
    "jay": "#f3ba73",
    "mark": "#72c8cb",
    "stan": "#d89bbd",
}
AGENT_NAMES = {
    "jay": "Jay",
    "mark": "Mark",
    "stan": "Stan",
}