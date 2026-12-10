"""Pygame side-view renderer for Horizontal Loop.

World rendering keeps the original Round 7 presentation: the level is drawn at
native pixel size by default, with a horizontal camera that follows the active
participant.  A lightweight user-controlled camera adds zoom (mouse wheel) and
pan (middle-drag) without changing the simulation.  Interface text (HUD,
communication feed, controls) is drawn directly at native window resolution so
it stays crisp, independent of camera zoom.
"""

import math

import pygame as pg

from .animation import AnimationState, SpriteBank
from .constants import VIEWPORT_HEIGHT, VIEWPORT_WIDTH


BG = (22, 26, 32)
BG_GRID = (30, 35, 43)
TERRAIN = (68, 76, 86)
TERRAIN_EDGE = (104, 114, 128)
START_TERRAIN = (58, 70, 82)
PLATFORM = (82, 92, 104)
DEST_TERRAIN = (64, 78, 74)
EXIT_COLOR = (224, 184, 96)
TEXT = (230, 234, 240)
DIM = (150, 158, 170)

CHAR_ACCENTS = {
    "overseer": (220, 95, 95),
    "jay": (120, 175, 225),
    "mark": (205, 165, 105),
    "stan": (135, 200, 155),
    "system": (180, 180, 195),
}

# Manual camera limits (task-specified range and wheel increment).
ZOOM_MIN = 0.5
ZOOM_MAX = 2.5
ZOOM_STEP = 0.1


def session_mode_label(engine, mode):
    """Return a single, unambiguous HUD label for the active participation mode."""
    participation = getattr(engine, "participation_mode", "spectator")
    if participation == "solo":
        return "Solo Overseer (human-controlled)"
    if participation == "cooperative":
        return "Cooperative (turn-based, human Overseer)"
    if mode == "manual":
        return "Spectator (manual stepping)"
    controllers = getattr(engine.scheduler, "controllers", {}) or {}
    uses_llm = any(
        "LLM" in type(c).__name__ or "CrossingLLM" in type(c).__name__
        for c in controllers.values() if c is not None
    )
    if uses_llm:
        return "Spectator (autonomous, LLM controllers)"
    return "Spectator (autonomous, offline controllers)"


def camera_x(focus_x, focus_width, window_width, world_width):
    """Horizontal camera offset, matching the original Round 7 behaviour."""
    offset = focus_x + focus_width / 2 - window_width / 2
    return max(0.0, min(offset, max(0.0, world_width - window_width)))


def _clamp_axis(value, world_size, visible_size):
    """Clamp a camera origin so the world stays within reach on one axis."""
    low = min(0.0, world_size - visible_size)
    high = max(0.0, world_size - visible_size)
    return max(low, min(value, high))


class Camera:
    """Presentation-only camera: zoom plus a world-space top-left origin.

    ``follow`` is True while the camera tracks the active participant (the
    original Round 7 behaviour).  Any manual zoom or pan disables following so
    the automatic camera never fights user input; ``reset`` re-enables it.
    """

    def __init__(self, world_width, world_height, zoom=1.0):
        self.world_w = float(world_width)
        self.world_h = float(world_height)
        self.zoom = float(zoom)
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.follow = True

    def set_world(self, world_width, world_height):
        self.world_w = float(world_width)
        self.world_h = float(world_height)

    def visible_size(self, window_w, window_h):
        return window_w / self.zoom, window_h / self.zoom

    def world_to_screen(self, wx, wy):
        return ((wx - self.cam_x) * self.zoom,
                (wy - self.cam_y) * self.zoom)

    def screen_to_world(self, sx, sy):
        return (sx / self.zoom + self.cam_x,
                sy / self.zoom + self.cam_y)

    def clamp(self, window_w, window_h):
        visible_w, visible_h = self.visible_size(window_w, window_h)
        self.cam_x = _clamp_axis(self.cam_x, self.world_w, visible_w)
        self.cam_y = _clamp_axis(self.cam_y, self.world_h, visible_h)
        return self

    def reset(self):
        """Restore the original 1:1 follow camera."""
        self.zoom = 1.0
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.follow = True
        return self

    def fit(self, window_w, window_h):
        """Fit the complete level into the window, centred, without scrolling."""
        zoom = min(window_w / self.world_w, window_h / self.world_h)
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        visible_w, visible_h = self.visible_size(window_w, window_h)
        self.cam_x = (self.world_w - visible_w) / 2.0
        self.cam_y = (self.world_h - visible_h) / 2.0
        self.follow = False
        self.clamp(window_w, window_h)
        return self

    def set_zoom(self, zoom, window_w, window_h, anchor=None):
        """Set an absolute zoom, keeping the world point under ``anchor`` fixed."""
        if anchor is None:
            anchor = (window_w / 2.0, window_h / 2.0)
        world_x, world_y = self.screen_to_world(anchor[0], anchor[1])
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, float(zoom)))
        self.cam_x = world_x - anchor[0] / self.zoom
        self.cam_y = world_y - anchor[1] / self.zoom
        self.follow = False
        self.clamp(window_w, window_h)
        return self

    def zoom_by(self, steps, window_w, window_h, anchor=None):
        target = round(self.zoom + steps * ZOOM_STEP, 2)
        return self.set_zoom(target, window_w, window_h, anchor)

    def pan_by(self, dx_screen, dy_screen, window_w, window_h):
        """Pan by a mouse delta in screen pixels (content follows the cursor)."""
        self.cam_x -= dx_screen / self.zoom
        self.cam_y -= dy_screen / self.zoom
        self.follow = False
        self.clamp(window_w, window_h)
        return self

    def follow_focus(self, focus_x, focus_width, window_w, window_h):
        """Track a participant horizontally, preserving the original top edge.

        The clamp mirrors the original Round 7 camera: when the world is
        narrower than the view it stays anchored to the left edge instead of
        being centred.
        """
        visible_w, _ = self.visible_size(window_w, window_h)
        offset = focus_x + focus_width / 2.0 - visible_w / 2.0
        self.cam_x = max(0.0, min(offset, max(0.0, self.world_w - visible_w)))
        self.cam_y = 0.0
        return self


def _scaled_rect(camera, x, y, rect_w, rect_h):
    """World rectangle -> integer screen rectangle under the camera transform."""
    sx, sy = camera.world_to_screen(x, y)
    return (int(round(sx)), int(round(sy)),
            max(1, int(round(rect_w * camera.zoom))),
            max(1, int(round(rect_h * camera.zoom))))


def run(engine, camera=None):
    pg.init()
    try:
        initial = (max(VIEWPORT_WIDTH, int(engine.level.world_width)),
                   max(VIEWPORT_HEIGHT, int(engine.level.world_height)))
        screen = pg.display.set_mode(initial, pg.RESIZABLE)
        pg.display.set_caption(f"Liminal Loop | Horizontal Loop | {engine.level_name}")
        clock = pg.time.Clock()
        small = pg.font.Font(None, 16)
        title = pg.font.Font(None, 28)

        if camera is None:
            camera = Camera(engine.level.world_width, engine.level.world_height)
        else:
            camera.set_world(engine.level.world_width, engine.level.world_height)

        sprite_bank = SpriteBank()
        ax_off, ay_off = sprite_bank.anchor_offset()
        sprite_cache = {}
        world_fonts = {}

        def world_font(size):
            size = max(8, int(round(size)))
            font = world_fonts.get(size)
            if font is None:
                font = pg.font.Font(None, size)
                world_fonts[size] = font
            return font

        def scaled_sprite(aid, frame_name, facing):
            base = sprite_bank.get_surface(aid, frame_name, facing)
            if base is None:
                return None
            if abs(camera.zoom - 1.0) < 1e-6:
                return base
            key = (aid, frame_name, facing, round(camera.zoom, 3))
            surf = sprite_cache.get(key)
            if surf is None:
                size = max(1, int(round(base.get_width() * camera.zoom)))
                surf = pg.transform.scale(base, (size, size))
                sprite_cache[key] = surf
            return surf

        anim_states = {aid: AnimationState() for aid in engine.agent_ids}
        last_attempt = engine.attempt_number
        last_level_id = engine.level.id

        scheduler = engine.scheduler
        mode = "manual"  # manual or auto
        selected = engine.selected_agent
        accumulator = 0.0
        running = True
        show_diag = False
        show_inspector = False
        show_geometry = False
        text_input = ""
        text_mode = False
        inspector_agent = engine.selected_agent
        dragging = False
        while running:
            dt = clock.tick(60) / 1000.0
            window_w, window_h = screen.get_size()
            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    running = False
                elif ev.type == pg.VIDEORESIZE:
                    window_w = max(1, ev.w)
                    window_h = max(1, ev.h)
                    screen = pg.display.set_mode((window_w, window_h), pg.RESIZABLE)
                elif ev.type == pg.MOUSEWHEEL:
                    if ev.y:
                        camera.zoom_by(ev.y, window_w, window_h, pg.mouse.get_pos())
                elif ev.type == pg.MOUSEBUTTONDOWN:
                    if ev.button == 2:
                        dragging = True
                    elif ev.button == 4:
                        camera.zoom_by(1, window_w, window_h, ev.pos)
                    elif ev.button == 5:
                        camera.zoom_by(-1, window_w, window_h, ev.pos)
                elif ev.type == pg.MOUSEBUTTONUP:
                    if ev.button == 2:
                        dragging = False
                elif ev.type == pg.MOUSEMOTION:
                    if dragging or getattr(ev, "buttons", (False, False, False))[1]:
                        camera.pan_by(ev.rel[0], ev.rel[1], window_w, window_h)
                elif ev.type == pg.KEYDOWN:
                    if ev.key == pg.K_ESCAPE:
                        running = False
                    elif ev.key == pg.K_HOME:
                        camera.reset()
                    elif ev.key == pg.K_f:
                        camera.fit(window_w, window_h)
                    elif ev.key in (pg.K_1, pg.K_2, pg.K_3):
                        idx = ev.key - pg.K_1
                        if idx < len(engine.agent_ids):
                            engine.select_agent(engine.agent_ids[idx])
                            selected = engine.selected_agent
                            inspector_agent = selected
                    elif ev.key == pg.K_TAB:
                        ids = engine.agent_ids
                        i = ids.index(selected) if selected in ids else 0
                        engine.select_agent(ids[(i + 1) % len(ids)])
                        selected = engine.selected_agent
                    elif ev.key == pg.K_m:
                        if mode == "manual":
                            mode = "auto"
                            scheduler.start()
                        else:
                            mode = "manual"
                            scheduler.pause()
                    elif ev.key == pg.K_SPACE:
                        if mode == "auto":
                            if scheduler.running:
                                scheduler.pause()
                            else:
                                scheduler.resume()
                    elif ev.key == pg.K_n:
                        if mode == "auto":
                            scheduler.request_single_step()
                            scheduler.resume()
                        else:
                            accumulator += engine.dt
                    elif ev.key in (pg.K_UP, pg.K_w):
                        if mode == "manual":
                            engine.jump(selected)
                    elif ev.key == pg.K_r:
                        if ev.mod & pg.KMOD_SHIFT:
                            engine.reset_session()
                        else:
                            engine.restart_attempt()
                        scheduler.reset()
                        mode = "manual"
                    elif ev.key == pg.K_i:
                        show_diag = not show_diag
                        show_inspector = show_diag
                    elif ev.key == pg.K_g:
                        show_geometry = not show_geometry
                    elif ev.key == pg.K_p:
                        if engine.completed and getattr(engine, "progression_enabled", False):
                            engine.advance_level()
                            scheduler.reset()
                            mode = "manual"
                    elif ev.key == pg.K_LEFTBRACKET:
                        ids = [l.id for l in __import__("liminal_loop.crossing.level", fromlist=["list_levels"]).list_levels()]
                        if ids:
                            idx = ids.index(engine.level_id) if engine.level_id in ids else 0
                            engine.change_level(ids[(idx - 1) % len(ids)])
                            scheduler.reset()
                            mode = "manual"
                    elif ev.key == pg.K_RIGHTBRACKET:
                        ids = [l.id for l in __import__("liminal_loop.crossing.level", fromlist=["list_levels"]).list_levels()]
                        if ids:
                            idx = ids.index(engine.level_id) if engine.level_id in ids else 0
                            engine.change_level(ids[(idx + 1) % len(ids)])
                            scheduler.reset()
                            mode = "manual"
                    elif ev.key == pg.K_t:
                        text_mode = not text_mode
                        text_input = ""
                    elif text_mode:
                        if ev.key == pg.K_RETURN:
                            if text_input.strip():
                                engine.send_overseer_message(text_input.strip())
                            text_input = ""
                            text_mode = False
                        elif ev.key == pg.K_ESCAPE:
                            text_input = ""
                            text_mode = False
                        elif ev.key == pg.K_BACKSPACE:
                            text_input = text_input[:-1]
                        else:
                            ch = ev.unicode
                            if ch and ch.isprintable() and len(text_input) < 400:
                                text_input += ch

            keys = pg.key.get_pressed()
            if mode == "manual" and selected in engine.agents:
                left = bool(keys[pg.K_LEFT] or keys[pg.K_a])
                right = bool(keys[pg.K_RIGHT] or keys[pg.K_d])
                engine.set_input(selected, left=left, right=right)
                for aid in engine.agent_ids:
                    if aid != selected:
                        engine.set_input(aid, left=False, right=False, jump=False)

            accumulator += dt
            if mode == "manual":
                while accumulator >= engine.dt:
                    engine.step()
                    accumulator -= engine.dt
            else:
                while accumulator >= engine.dt:
                    scheduler.update(engine.dt)
                    accumulator -= engine.dt

            # Presentation delay countdown (does not affect simulation determinism).
            if engine.reset_pending:
                engine.reset_timer -= dt
                if engine.reset_timer <= 0:
                    engine.reset_pending = False
                    engine.reset_timer = 0.0

            # Draw directly to the window at native resolution.
            window_w, window_h = screen.get_size()
            level = engine.level
            if level.id != last_level_id:
                camera.set_world(level.world_width, level.world_height)
                camera.reset()

            # Sync animation states on attempt or level reset.
            if engine.attempt_number != last_attempt or engine.level.id != last_level_id:
                anim_states = {aid: AnimationState() for aid in engine.agent_ids}
                last_attempt = engine.attempt_number
                last_level_id = engine.level.id
            for aid in engine.agent_ids:
                if aid not in anim_states:
                    anim_states[aid] = AnimationState()

            focus_id = selected if selected in engine.agents else (
                scheduler.active_agent if scheduler.active_agent in engine.agents else None)
            if focus_id is None and engine.agents:
                focus_id = engine.agent_ids[0]
            if camera.follow:
                if focus_id is not None:
                    body = engine.agents[focus_id]
                    camera.follow_focus(body.x, body.width, window_w, window_h)
                else:
                    camera.cam_x = _clamp_axis(
                        0.0, camera.world_w,
                        camera.visible_size(window_w, window_h)[0])

            zoom = camera.zoom
            screen.fill(BG)

            def to_screen(rx, ry):
                sx, sy = camera.world_to_screen(rx, ry)
                return int(round(sx)), int(round(sy))

            # Subtle institutional background grid (world space).
            grid_step = 64
            visible_w, visible_h = camera.visible_size(window_w, window_h)
            first_gx = int(math.floor(camera.cam_x / grid_step)) * grid_step
            gx = first_gx
            while gx <= camera.cam_x + visible_w + grid_step:
                sx, _ = to_screen(gx, 0)
                pg.draw.line(screen, BG_GRID, (sx, 0), (sx, window_h), 1)
                gx += grid_step
            first_gy = int(math.floor(camera.cam_y / grid_step)) * grid_step
            gy = first_gy
            while gy <= camera.cam_y + visible_h + grid_step:
                _, sy = to_screen(0, gy)
                pg.draw.line(screen, BG_GRID, (0, sy), (window_w, sy), 1)
                gy += grid_step

            edge_width = max(1, int(round(2 * zoom)))
            outline_width = 1

            start_set = set(tuple(r) for r in level.start_terrain)
            dest_set = set(tuple(r) for r in level.destination_terrain)
            platform_set = set(tuple(r) for r in level.platforms)
            for rect in level.solids:
                x, y, rw, rh = rect
                sr = _scaled_rect(camera, x, y, rw, rh)
                color = TERRAIN
                if tuple(rect) in start_set:
                    color = START_TERRAIN
                elif tuple(rect) in dest_set:
                    color = DEST_TERRAIN
                elif tuple(rect) in platform_set:
                    color = PLATFORM
                pg.draw.rect(screen, color, sr)
                pg.draw.line(screen, TERRAIN_EDGE, (sr[0], sr[1]),
                             (sr[0] + sr[2] - 1, sr[1]), edge_width)
                pg.draw.rect(screen, (45, 52, 60), sr, outline_width)

            # Cooperative mechanisms: pressure plates, release switches, doors.
            for plate in getattr(level, "pressure_plates", []) or []:
                px, py, pw, ph = plate["rect"]
                sr = _scaled_rect(camera, px, py, pw, ph)
                active = engine.mechanism_state.get("pressure_plates", {}).get(plate.get("id"), False)
                p_col = (95, 195, 130) if active else (150, 120, 75)
                pad_h = max(1, int(round((max(4, int(ph) // 2) if active else int(ph)) * zoom)))
                pad_h = min(pad_h, sr[3])
                pg.draw.rect(screen, p_col, (sr[0], sr[1] + sr[3] - pad_h, sr[2], pad_h))
                pg.draw.rect(screen, (210, 215, 220), (sr[0], sr[1] + sr[3] - pad_h, sr[2], pad_h), 1)

            for rel in getattr(level, "release_mechanisms", []) or []:
                rx, ry, rw, rh = rel["rect"]
                sr = _scaled_rect(camera, rx, ry, rw, rh)
                active = engine.mechanism_state.get("releases", {}).get(rel.get("id"), False)
                r_col = (95, 185, 220) if active else (180, 95, 95)
                pg.draw.rect(screen, r_col, sr)
                pg.draw.rect(screen, (220, 225, 230), sr, 1)

            for door in getattr(level, "doors", []) or []:
                dx, dy, dw, dh = door["rect"]
                sr = _scaled_rect(camera, dx, dy, dw, dh)
                is_open = engine.mechanism_state.get("doors", {}).get(door.get("id"), "closed") == "open"
                if is_open:
                    pg.draw.rect(screen, (85, 150, 115), sr, 1)
                else:
                    pg.draw.rect(screen, (140, 72, 72), sr)
                    pg.draw.rect(screen, (205, 125, 125), sr, edge_width)

            ex, ey, ew, eh = level.exit_region
            sr = _scaled_rect(camera, ex, ey, ew, eh)
            pg.draw.rect(screen, (48, 56, 48), sr)
            pg.draw.rect(screen, EXIT_COLOR, sr, edge_width)

            for aid in engine.agent_ids:
                body = engine.agents[aid]
                if body.exited:
                    continue
                bx, by = to_screen(body.x, body.y)
                anim = anim_states[aid]
                frame_name = anim.update(dt, body.vx, body.vy, body.grounded)
                surf = scaled_sprite(aid, frame_name, anim.facing)
                if surf is not None:
                    center_x, _ = camera.world_to_screen(body.x + body.width / 2, body.y)
                    _, bottom_y = camera.world_to_screen(body.x, body.y + body.height)
                    sprite_scale = surf.get_width() / max(1, sprite_bank.display_size)
                    draw_x = int(round(center_x - ax_off * sprite_scale))
                    draw_y = int(round(bottom_y - ay_off * sprite_scale))
                    screen.blit(surf, (draw_x, draw_y))
                else:
                    color = pg.Color(body.color)
                    pg.draw.rect(screen, color, _scaled_rect(
                        camera, body.x, body.y, body.width, body.height))

                if show_diag or show_geometry:
                    pg.draw.rect(screen, (255, 220, 90), _scaled_rect(
                        camera, body.x, body.y, body.width, body.height), 1)

                center_sx, _ = camera.world_to_screen(body.x + body.width / 2, body.y)
                if aid == scheduler.active_agent or aid == selected:
                    accent = CHAR_ACCENTS.get(aid, (255, 255, 255))
                    pg.draw.polygon(screen, accent, [
                        (int(center_sx), int(by - 6 * zoom)),
                        (int(center_sx - 4 * zoom), int(by - 12 * zoom)),
                        (int(center_sx + 4 * zoom), int(by - 12 * zoom)),
                    ])
                label = world_font(16 * zoom).render(
                    body.name, True, CHAR_ACCENTS.get(aid, TEXT))
                screen.blit(label, (int(center_sx) - label.get_width() // 2,
                                    int(by - 26 * zoom)))

            _, fall_y = to_screen(0, level.fall_boundary)
            pg.draw.line(screen, (180, 80, 80), (0, fall_y), (window_w, fall_y), 1)

            screen.blit(title.render(f"Horizontal Loop - {engine.level_name}", True, TEXT), (10, 8))
            # Distinct, unambiguous session label (participation + autonomy).
            screen.blit(small.render(f"Session: {session_mode_label(engine, mode)}", True,
                                     CHAR_ACCENTS.get("overseer", TEXT)), (10, 36))
            zoom_label = small.render(f"Zoom: {int(round(zoom * 100))}%", True, DIM)
            screen.blit(zoom_label, (window_w - zoom_label.get_width() - 10, 8))
            status = (f"Selected: {engine.agents[selected].name if selected in engine.agents else selected}   "
                      f"Tick: {engine.tick_count}   Exited: {len(engine.exited)}/{len(engine.agent_ids)}   "
                      f"Attempt: {engine.attempt_number}   Failed: {engine.failed_attempts}")
            screen.blit(small.render(status, True, DIM), (10, 52))
            sched = (f"Sched: {'RUN' if scheduler.running else 'PAUSE'}   Decisions: {scheduler.decision_count}   "
                     f"TotalDec: {engine.total_decisions}   AttemptDec: {engine.decisions_this_attempt}   "
                     f"Current: {scheduler.active_agent or '-'}   Action: {scheduler.current_action}")
            screen.blit(small.render(sched, True, DIM), (10, 68))
            if selected in engine.agents:
                b = engine.agents[selected]
                info = f"pos=({b.x:.1f},{b.y:.1f}) vel=({b.vx:.1f},{b.vy:.1f}) grounded={b.grounded}"
                screen.blit(small.render(info, True, DIM), (10, 84))
            # Memory counts are keyed by autonomous participants only.  The
            # human-controlled Overseer intentionally has no agent memory, so
            # iterate the memory mapping rather than all physical participants.
            mem_counts = "Mem (autonomous): " + ", ".join(
                f"{aid}:{len(mem.recent_actions)}/"
                f"{len(mem.significant_movements)}/{len(mem.shared_resets)}"
                for aid, mem in engine.agent_memories.items())
            if not engine.agent_memories:
                mem_counts = "Mem (autonomous): none"
            screen.blit(small.render(mem_counts, True, DIM), (10, 100))
            if engine.last_failure_record is not None:
                fr = engine.last_failure_record
                reset_text = (f"Last reset: attempt {fr.attempt_number} by {fr.failed_agent} "
                              f"({fr.failure_reason})")
                screen.blit(small.render(reset_text, True, DIM), (10, 116))
            if engine.last_outcome is not None:
                lo = engine.last_outcome
                d = lo.to_dict() if hasattr(lo, "to_dict") else lo
                outcome_text = f"Last: {d.get('agent')} {d.get('status')} actual={d.get('actual_displacement'):.1f}"
                screen.blit(small.render(outcome_text, True, DIM), (10, 132))
            if engine.reset_pending:
                msg = small.render(f"Team restarting (attempt {engine.attempt_number})...", True, (220, 100, 100))
                screen.blit(msg, (window_w // 2 - msg.get_width() // 2, window_h // 2 - 20))
            # Waiting status.
            if getattr(scheduler, "pending", None) is not None:
                pa = getattr(scheduler, "pending_agent", None) or "agent"
                wait_text = f"Waiting for {pa} LLM response..."
                screen.blit(small.render(wait_text, True, (220, 180, 100)), (10, 148))
            # Token stats.
            try:
                llm = engine.status().get("llm", {})
                tstat = (f"LLM req={llm.get('requests',0)} ok={llm.get('successful',0)} "
                         f"tok={llm.get('total_tokens',0)}")
                screen.blit(small.render(tstat, True, DIM), (10, 164))
            except Exception:
                pass
            # Conversation feed with character accents.
            conv_y = 180
            msgs = list(engine.conversation)[-5:]
            for i, m in enumerate(msgs):
                sender = str(m.get("sender", "?"))
                text = str(m.get("text", m.get("content", "")))
                line = f"{sender}: {text}"
                if len(line) > 84:
                    line = line[:81] + "..."
                msg_color = CHAR_ACCENTS.get(sender.lower(), DIM)
                screen.blit(small.render(line, True, msg_color), (10, conv_y + i * 15))
            if getattr(scheduler, "waiting_for_human", False):
                turn_banner = small.render(
                    "OVERSEER TURN: Enter action or press Space/N to pass/step", True, CHAR_ACCENTS["overseer"]
                )
                screen.blit(turn_banner, (10, window_h - 72))
            if text_mode:
                prompt = small.render(f"Overseer> {text_input}", True, TEXT)
                screen.blit(prompt, (10, window_h - 54))
            # Controls stay at native resolution and wrap across two lines.
            controls_top = ("M auto/manual  Space pause/resume  N single step  Arrows/A-D manual  "
                            "Up/W jump  R restart attempt  Shift+R new session")
            controls_bottom = ("I diagnostics  G geometry  T overseer text  Wheel zoom  "
                               "Middle-drag pan  Home 1:1  F fit  Esc quit")
            screen.blit(small.render(controls_top, True, DIM), (10, window_h - 36))
            screen.blit(small.render(controls_bottom, True, DIM), (10, window_h - 20))

            if engine.completed:
                msg = small.render("LEVEL COMPLETE", True, EXIT_COLOR)
                screen.blit(msg, (window_w // 2 - msg.get_width() // 2, window_h // 2))
            if engine.failed:
                msg = small.render("FAILED (out of bounds)", True, (220, 100, 100))
                screen.blit(msg, (window_w // 2 - msg.get_width() // 2, window_h // 2))

            if show_diag:
                panel_y = 132
                mem = engine.agent_memories.get(selected) if selected in engine.agent_memories else None
                lines = [f"Diagnostics: {selected}"]
                if mem is not None:
                    lines.append(f"recent_actions={len(mem.recent_actions)} significant={len(mem.significant_movements)} shared={len(mem.shared_resets)}")
                    for rec in list(mem.shared_resets)[-2:]:
                        lines.append(f"reset: attempt {rec.get('attempt')} by {rec.get('triggered_by')}")
                lines.append(f"attempt_history={len(engine.attempt_history)}")
                for a in engine.attempt_history[-3:]:
                    lines.append(f"attempt {a.get('attempt')}: {a.get('status')} dec={a.get('decisions')} ticks={a.get('ticks')}")
                for i, line in enumerate(lines):
                    screen.blit(small.render(line, True, DIM), (10, panel_y + i * 14))

            # Geometry debug overlays (world space, scaled by the camera).
            if show_geometry:
                geo_font = world_font(16 * zoom)
                for aid in engine.agent_ids:
                    body = engine.agents[aid]
                    if body.exited:
                        continue
                    bx, by = to_screen(body.x, body.y)
                    pg.draw.rect(screen, (255, 0, 255), _scaled_rect(
                        camera, body.x, body.y, body.width, body.height), 1)
                    coord = geo_font.render(f"{aid} ({body.x:.0f},{body.y:.0f})", True, (255, 0, 255))
                    screen.blit(coord, (bx, int(by - 28 * zoom)))
                for i, rect in enumerate(level.platforms):
                    x, y, rw, rh = rect
                    sr = _scaled_rect(camera, x, y, rw, rh)
                    pg.draw.rect(screen, (0, 255, 255), sr, 1)
                    pid = geo_font.render(f"P{i} [{x:.0f},{y:.0f} {rw:.0f}x{rh:.0f}]", True, (0, 255, 255))
                    screen.blit(pid, (sr[0], int(sr[1] - 14 * zoom)))
                ex, ey, ew, eh = level.exit_region
                sr = _scaled_rect(camera, ex, ey, ew, eh)
                pg.draw.rect(screen, (255, 255, 0), sr, 1)
                _, fall_y = to_screen(0, level.fall_boundary)
                pg.draw.line(screen, (255, 0, 0), (0, fall_y), (window_w, fall_y),
                             max(1, int(round(2 * zoom))))

            # Developer inspector panel.
            if show_inspector:
                info = engine.inspect_agent(inspector_agent)
                px = window_w - 320
                py = 8
                panel_lines = [f"Inspector: {inspector_agent}"]
                panel_lines.append(f"mode={info.get('controller_mode')} provider={info.get('provider')} model={info.get('model')}")
                panel_lines.append(f"pos={info.get('position')} vel={info.get('velocity')} grounded={info.get('grounded')}")
                panel_lines.append(f"exited={info.get('exited')} oob={info.get('out_of_bounds')}")
                panel_lines.append(f"req={info.get('request_count')} ok={info.get('successful_requests')} fail={info.get('failed_requests')} retry={info.get('retry_count')}")
                panel_lines.append(f"tokens in/out/total={info.get('input_tokens')}/{info.get('output_tokens')}/{info.get('total_tokens')}")
                panel_lines.append(f"latency={info.get('latest_latency')} pending={info.get('pending')}")
                if info.get("latest_error"):
                    panel_lines.append(f"error={str(info.get('latest_error'))[:40]}")
                panel_lines.append(f"recent_actions={len(info.get('recent_personal_actions', []))} sig={len(info.get('significant_movements', []))} resets={len(info.get('shared_resets', []))}")
                for i, line in enumerate(panel_lines):
                    screen.blit(small.render(line, True, TEXT), (px, py + i * 14))

            pg.display.flip()

    finally:
        pg.quit()
