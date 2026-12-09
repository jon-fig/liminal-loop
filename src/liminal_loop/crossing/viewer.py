"""Pygame side-view renderer for The Crossing."""

import pygame as pg

from .constants import VIEWPORT_HEIGHT, VIEWPORT_WIDTH
from .level import Level


BG = (23, 36, 37)
TERRAIN = (90, 105, 96)
START_TERRAIN = (70, 95, 80)
PLATFORM = (120, 135, 118)
DEST_TERRAIN = (95, 110, 90)
EXIT_COLOR = (240, 195, 106)
TEXT = (230, 235, 230)
DIM = (150, 160, 150)


def run(engine):
    pg.init()
    try:
        screen = pg.display.set_mode((VIEWPORT_WIDTH, VIEWPORT_HEIGHT), pg.RESIZABLE)
        pg.display.set_caption(f"Liminal Loop | {engine.scenario_name} | {engine.level_name}")
        clock = pg.time.Clock()
        font = pg.font.Font(None, 20)
        small = pg.font.Font(None, 16)
        title = pg.font.Font(None, 28)

        selected = engine.selected_agent
        accumulator = 0.0
        running = True
        while running:
            dt = clock.tick(60) / 1000.0
            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    running = False
                elif ev.type == pg.KEYDOWN:
                    if ev.key == pg.K_ESCAPE:
                        running = False
                    elif ev.key in (pg.K_1, pg.K_2, pg.K_3):
                        idx = ev.key - pg.K_1
                        if idx < len(engine.agent_ids):
                            engine.select_agent(engine.agent_ids[idx])
                            selected = engine.selected_agent
                    elif ev.key == pg.K_TAB:
                        ids = engine.agent_ids
                        i = ids.index(selected) if selected in ids else 0
                        engine.select_agent(ids[(i + 1) % len(ids)])
                        selected = engine.selected_agent
                    elif ev.key in (pg.K_SPACE, pg.K_UP, pg.K_w):
                        engine.jump(selected)
                    elif ev.key == pg.K_r:
                        engine.reset()
                    elif ev.key == pg.K_LEFT:
                        pass
                elif ev.type == pg.VIDEORESIZE:
                    pass

            keys = pg.key.get_pressed()
            if selected in engine.agents:
                left = bool(keys[pg.K_LEFT] or keys[pg.K_a])
                right = bool(keys[pg.K_RIGHT] or keys[pg.K_d])
                engine.set_input(selected, left=left, right=right)

            accumulator += dt
            while accumulator >= engine.dt:
                engine.step()
                accumulator -= engine.dt

            # Draw.
            w, h = screen.get_size()
            level = engine.level
            world_w = level.world_width
            world_h = level.world_height
            # Camera follows selected agent.
            if selected in engine.agents:
                ax = engine.agents[selected].x
                cam_x = ax + engine.agents[selected].width / 2 - w / 2
            else:
                cam_x = 0
            cam_x = max(0.0, min(cam_x, max(0.0, world_w - w)))
            cam_y = 0.0

            screen.fill(BG)

            def to_screen(rx, ry):
                return int(rx - cam_x), int(ry - cam_y)

            # Solids.
            start_set = set(tuple(r) for r in level.start_terrain)
            dest_set = set(tuple(r) for r in level.destination_terrain)
            platform_set = set(tuple(r) for r in level.platforms)
            for rect in level.solids:
                x, y, rw, rh = rect
                sx, sy = to_screen(x, y)
                color = TERRAIN
                if tuple(rect) in start_set:
                    color = START_TERRAIN
                elif tuple(rect) in dest_set:
                    color = DEST_TERRAIN
                elif tuple(rect) in platform_set:
                    color = PLATFORM
                pg.draw.rect(screen, color, (sx, sy, int(rw), int(rh)))
                # Boundary outline.
                pg.draw.rect(screen, (60, 70, 62), (sx, sy, int(rw), int(rh)), 1)

            # Exit region.
            ex, ey, ew, eh = level.exit_region
            sx, sy = to_screen(ex, ey)
            pg.draw.rect(screen, EXIT_COLOR, (sx, sy, int(ew), int(eh)), 2)

            # Agents.
            for aid in engine.agent_ids:
                body = engine.agents[aid]
                if body.exited:
                    continue
                bx, by = to_screen(body.x, body.y)
                color = pg.Color(body.color)
                pg.draw.rect(screen, color, (bx, by, int(body.width), int(body.height)))
                if aid == selected:
                    pg.draw.rect(screen, (255, 255, 255), (bx - 2, by - 2, int(body.width) + 4, int(body.height) + 4), 2)
                label = small.render(body.name, True, TEXT)
                screen.blit(label, (bx, by - 16))

            # Fall boundary line.
            fy = level.fall_boundary - cam_y
            pg.draw.line(screen, (180, 80, 80), (0, int(fy)), (w, int(fy)), 1)

            # HUD.
            screen.blit(title.render(f"{engine.scenario_name} - {engine.level_name}", True, TEXT), (10, 8))
            status = f"Selected: {engine.agents[selected].name if selected in engine.agents else selected}   Tick: {engine.tick_count}   Exited: {len(engine.exited)}/{len(engine.agent_ids)}"
            screen.blit(small.render(status, True, DIM), (10, 36))
            if selected in engine.agents:
                b = engine.agents[selected]
                info = f"pos=({b.x:.1f},{b.y:.1f}) vel=({b.vx:.1f},{b.vy:.1f}) grounded={b.grounded}"
                screen.blit(small.render(info, True, DIM), (10, 52))
            controls = "Arrows/A-D move selected  Space/Up/W jump  1/2/3/Tab select  R reset  Esc quit"
            screen.blit(small.render(controls, True, DIM), (10, h - 20))

            if engine.completed:
                msg = small.render("LEVEL COMPLETE", True, EXIT_COLOR)
                screen.blit(msg, (w // 2 - msg.get_width() // 2, h // 2))

            pg.display.flip()

        # Keep engine not running.
    finally:
        pg.quit()


# Alias
def run_viewer(engine):
    run(engine)