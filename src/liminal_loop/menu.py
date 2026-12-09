"""Graphical scenario selection and Horizontal Loop configuration menu."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import pygame as pg

from .crossing.constants import VIEWPORT_HEIGHT, VIEWPORT_WIDTH
from .crossing.level import LEVEL_REGISTRY
from .llm.settings import Settings

PARTICIPATION_MODES = ("spectator", "solo", "cooperative")
LEVEL_IDS = ("first_steps", "the_ascent", "the_detour", "common_ground")
PROGRESSIONS = ("single", "campaign")
CONTROLLERS = ("offline", "llm")


@dataclass
class HorizontalLoopConfig:
    participation: str = "spectator"
    level: str = "first_steps"
    progression: str = "single"
    controller: str = "offline"


def validate_horizontal_loop_config(cfg: HorizontalLoopConfig) -> Tuple[bool, str]:
    if cfg.participation not in PARTICIPATION_MODES:
        return False, f"Unsupported participation mode: {cfg.participation}"
    if cfg.level not in LEVEL_REGISTRY:
        return False, f"Unknown level: {cfg.level}"
    lvl = LEVEL_REGISTRY[cfg.level]
    supported = getattr(lvl, "supported_participation_modes", ["spectator", "solo", "cooperative"])
    if cfg.participation not in supported:
        return False, f"Level '{lvl.name}' does not support {cfg.participation} mode"
    if cfg.progression not in PROGRESSIONS:
        return False, f"Unsupported progression mode: {cfg.progression}"
    if cfg.participation != "solo" and cfg.controller not in CONTROLLERS:
        return False, f"Unsupported controller mode: {cfg.controller}"
    if cfg.participation != "solo" and cfg.controller == "llm":
        try:
            settings = Settings.load()
        except ValueError as exc:
            return False, f"LLM configuration error: {exc}"
        if settings.mode != "llm":
            return False, "LLM mode is not enabled in environment settings (LIMINAL_MODE=llm required)"
    return True, ""


def run_menu() -> Optional[Tuple[str, Optional[HorizontalLoopConfig]]]:
    """Run the Liminal Loop graphical scenario selection menu.

    Returns ``("registry", None)``, ``("horizontal_loop", config)``, or ``None`` on exit.
    """
    pg.init()
    try:
        screen = pg.display.set_mode((VIEWPORT_WIDTH, VIEWPORT_HEIGHT), pg.RESIZABLE)
        pg.display.set_caption("Liminal Loop | Scenario Selection")
        clock = pg.time.Clock()
        title_font = pg.font.Font(None, 40)
        font = pg.font.Font(None, 24)
        small = pg.font.Font(None, 18)

        screen_state = "main"  # "main" or "hl_config"
        main_idx = 0
        main_items = ["Registry Annex", "Horizontal Loop", "Exit"]

        cfg = HorizontalLoopConfig()
        cfg_idx = 0
        error_msg = ""

        while True:
            clock.tick(60)
            fields = ["participation", "level", "progression"]
            if cfg.participation != "solo":
                fields.append("controller")
            fields.extend(["start", "back", "exit"])
            if cfg_idx >= len(fields):
                cfg_idx = 0

            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    return None
                if ev.type == pg.KEYDOWN:
                    if ev.key == pg.K_ESCAPE:
                        if screen_state == "hl_config":
                            screen_state = "main"
                            error_msg = ""
                        else:
                            return None
                    elif screen_state == "main":
                        if ev.key in (pg.K_UP, pg.K_w):
                            main_idx = (main_idx - 1) % len(main_items)
                        elif ev.key in (pg.K_DOWN, pg.K_s):
                            main_idx = (main_idx + 1) % len(main_items)
                        elif ev.key in (pg.K_RETURN, pg.K_SPACE):
                            choice = main_items[main_idx]
                            if choice == "Registry Annex":
                                return ("registry", None)
                            if choice == "Horizontal Loop":
                                screen_state = "hl_config"
                                error_msg = ""
                            else:
                                return None
                    elif screen_state == "hl_config":
                        if ev.key in (pg.K_UP, pg.K_w):
                            cfg_idx = (cfg_idx - 1) % len(fields)
                        elif ev.key in (pg.K_DOWN, pg.K_s):
                            cfg_idx = (cfg_idx + 1) % len(fields)
                        elif ev.key in (pg.K_LEFT, pg.K_a, pg.K_RIGHT, pg.K_d):
                            delta = 1 if ev.key in (pg.K_RIGHT, pg.K_d) else -1
                            f = fields[cfg_idx]
                            if f == "participation":
                                cfg.participation = PARTICIPATION_MODES[(PARTICIPATION_MODES.index(cfg.participation) + delta) % len(PARTICIPATION_MODES)]
                            elif f == "level":
                                cfg.level = LEVEL_IDS[(LEVEL_IDS.index(cfg.level) + delta) % len(LEVEL_IDS)]
                            elif f == "progression":
                                cfg.progression = PROGRESSIONS[(PROGRESSIONS.index(cfg.progression) + delta) % len(PROGRESSIONS)]
                            elif f == "controller":
                                cfg.controller = CONTROLLERS[(CONTROLLERS.index(cfg.controller) + delta) % len(CONTROLLERS)]
                            error_msg = ""
                        elif ev.key in (pg.K_RETURN, pg.K_SPACE):
                            f = fields[cfg_idx]
                            if f == "start":
                                ok, err = validate_horizontal_loop_config(cfg)
                                if ok:
                                    return ("horizontal_loop", cfg)
                                error_msg = err
                            elif f == "back":
                                screen_state = "main"
                                error_msg = ""
                            elif f == "exit":
                                return None

            screen.fill((22, 26, 32))
            w, h = screen.get_size()
            if screen_state == "main":
                hdr = title_font.render("LIMINAL LOOP", True, (230, 234, 240))
                screen.blit(hdr, (w // 2 - hdr.get_width() // 2, 90))
                sub = small.render("Select Scenario", True, (150, 158, 170))
                screen.blit(sub, (w // 2 - sub.get_width() // 2, 138))
                for i, item in enumerate(main_items):
                    col = (224, 184, 96) if i == main_idx else (200, 206, 214)
                    prefix = "> " if i == main_idx else "  "
                    txt = font.render(prefix + item, True, col)
                    screen.blit(txt, (w // 2 - 100, 200 + i * 42))
            else:
                hdr = title_font.render("HORIZONTAL LOOP", True, (230, 234, 240))
                screen.blit(hdr, (w // 2 - hdr.get_width() // 2, 60))
                labels = {
                    "participation": f"Participation: {cfg.participation}",
                    "level": f"Level: {LEVEL_REGISTRY[cfg.level].name}",
                    "progression": f"Progression: {cfg.progression}",
                    "controller": f"Autonomous Controller: {cfg.controller}",
                    "start": "[ Start Session ]",
                    "back": "[ Back ]",
                    "exit": "[ Exit ]",
                }
                for i, f in enumerate(fields):
                    col = (224, 184, 96) if i == cfg_idx else (200, 206, 214)
                    prefix = "> " if i == cfg_idx else "  "
                    txt = font.render(prefix + labels[f], True, col)
                    screen.blit(txt, (w // 2 - 160, 140 + i * 36))
                if error_msg:
                    err_surf = small.render(error_msg, True, (220, 95, 95))
                    screen.blit(err_surf, (w // 2 - err_surf.get_width() // 2, h - 70))

            hint = small.render("Up/Down: Navigate   Left/Right: Change   Enter: Select   Esc: Back/Quit", True, (130, 138, 150))
            screen.blit(hint, (w // 2 - hint.get_width() // 2, h - 32))
            pg.display.flip()
    finally:
        pg.quit()
