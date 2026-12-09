"""Character sprite loading and animation state machine for Horizontal Loop."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

import pygame

SPRITE_ROOT = Path(__file__).resolve().parent.parent / "assets" / "sprites"

IDLE_FRAME_DURATION = 0.75
WALK_FRAME_DURATION = 0.14  # ~7.1 fps
LAND_DURATION = 0.12        # 120 ms
DEFAULT_DISPLAY_SIZE = 48   # 64x64 scaled to 48x48 (0.75x)


@dataclass
class AnimationState:
    """Presentation-only animation state for a single participant."""

    facing: str = "right"
    state: str = "idle"
    timer: float = 0.0
    land_timer: float = 0.0
    was_on_ground: bool = True

    def reset(self) -> None:
        self.facing = "right"
        self.state = "idle"
        self.timer = 0.0
        self.land_timer = 0.0
        self.was_on_ground = True

    def update(self, dt: float, vx: float, vy: float, on_ground: bool) -> str:
        dt = max(0.0, float(dt))
        if vx > 5.0:
            self.facing = "right"
        elif vx < -5.0:
            self.facing = "left"

        # Detect landing transition once per airborne -> grounded event.
        if on_ground and not self.was_on_ground:
            self.land_timer = LAND_DURATION
        self.was_on_ground = on_ground

        if not on_ground:
            self.land_timer = 0.0
            new_state = "jump" if vy < 0.0 else "fall"
        elif self.land_timer > 0.0:
            self.land_timer = max(0.0, self.land_timer - dt)
            new_state = "land"
        elif abs(vx) > 5.0:
            new_state = "walk"
        else:
            new_state = "idle"

        if new_state != self.state:
            self.state = new_state
            self.timer = 0.0
        else:
            self.timer += dt
        return self.frame_name()

    def frame_name(self) -> str:
        if self.state == "walk":
            idx = int(self.timer / WALK_FRAME_DURATION) % 4
            return f"walk_{idx}"
        if self.state == "idle":
            idx = int(self.timer / IDLE_FRAME_DURATION) % 2
            return f"idle_{idx}"
        if self.state in ("jump", "fall", "land"):
            return self.state
        return "idle_0"


class SpriteBank:
    """Caches loaded, scaled, and horizontally flipped character sprites."""

    def __init__(self, root: Path = SPRITE_ROOT, display_size: int = DEFAULT_DISPLAY_SIZE):
        self.root = Path(root)
        self.display_size = display_size
        self._manifest: Optional[dict] = None
        self._cache: Dict[Tuple[str, str, str], pygame.Surface] = {}

    def manifest(self) -> dict:
        if self._manifest is None:
            manifest_path = self.root / "manifest.json"
            self._manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return self._manifest

    def anchor_offset(self) -> Tuple[int, int]:
        m = self.manifest()
        frame_w = m["frame_size"][0]
        ax, ay = m["anchor"]
        scale = self.display_size / max(1, frame_w)
        return int(round(ax * scale)), int(round(ay * scale))

    def get_surface(self, character_id: str, frame_name: str, facing: str = "right") -> Optional[pygame.Surface]:
        key = (character_id, frame_name, facing)
        if key in self._cache:
            return self._cache[key]

        m = self.manifest()
        char_info = m.get("characters", {}).get(character_id)
        if not char_info:
            return None
        rel_path = char_info.get("frames", {}).get(frame_name)
        if not rel_path:
            return None
        full_path = self.root / rel_path
        if not full_path.exists():
            return None

        try:
            surf = pygame.image.load(str(full_path))
        except pygame.error:
            from PIL import Image
            with Image.open(full_path) as im:
                rgba = im.convert("RGBA")
                surf = pygame.image.frombytes(rgba.tobytes(), rgba.size, "RGBA")
        if pygame.display.get_surface() is not None:
            surf = surf.convert_alpha()
        if surf.get_width() != self.display_size or surf.get_height() != self.display_size:
            surf = pygame.transform.scale(surf, (self.display_size, self.display_size))
        self._cache[(character_id, frame_name, "right")] = surf
        flipped = pygame.transform.flip(surf, True, False)
        self._cache[(character_id, frame_name, "left")] = flipped
        return self._cache[key]
