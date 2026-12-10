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

# Presentation delay (seconds) between a failed attempt and the next attempt (graphical).
RESET_PRESENTATION_DELAY = 1.0

# Memory limits (defaults; see crossing/memory.py).
MEMORY_RECENT_PERSONAL_ACTIONS = 6
MEMORY_SIGNIFICANT_MOVEMENTS = 4
MEMORY_SHARED_RESETS = 3
DETAILED_ATTEMPT_RECORDS = 10

# Communication limits (Round 4).
COMMUNICATION_HISTORY_LIMIT = 8
MAX_COMMUNICATION_MESSAGES = COMMUNICATION_HISTORY_LIMIT
MAX_COMMUNICATION_HISTORY = COMMUNICATION_HISTORY_LIMIT
RECENT_COMMUNICATION_LIMIT = COMMUNICATION_HISTORY_LIMIT
MAX_MESSAGE_LENGTH = 400
MAX_SPEECH_LENGTH = 400
MAX_OVERSEER_MESSAGE_LENGTH = 400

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