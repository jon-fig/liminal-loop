"""Pygame side-view renderer for Horizontal Loop.

World rendering and interface rendering are deliberately separate: the whole
level is fitted into a centered gameplay area, while all text (HUD, menus,
communication feed and controls) is drawn at native window resolution so it
stays crisp at any window size.
"""

import pygame as pg

from .animation import AnimationState, SpriteBank
from .constants import VIEWPORT_HEIGHT, VIEWPORT_WIDTH, WORLD_HEIGHT, WORLD_WIDTH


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

HUD_TOP_HEIGHT = 140
HUD_BOTTOM_HEIGHT = 112
WIDE_WINDOW_MIN_WIDTH = 1100
WIDE_HUD_BOTTOM_HEIGHT = 72

CHAR_ACCENTS = {
    "overseer": (220, 95, 95),
    "jay": (120, 175, 225),
    "mark": (205, 165, 105),
    "stan": (135, 200, 155),
    "system": (180, 180, 195),
}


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


def fit_viewport(window_width, window_height, logical_width=WORLD_WIDTH,
                 logical_height=WORLD_HEIGHT):
    """Return (dest_rect, scale) fitting ``logical`` into the window, centered.

    Aspect ratio is preserved on both axes; excess space becomes bars.  The
    level dimensions are the default logical size so callers can fit a whole
    level without hard-coded viewport constants.
    """
    logical_width = max(1, int(logical_width))
    logical_height = max(1, int(logical_height))
    window_width = max(1, int(window_width))
    window_height = max(1, int(window_height))
    scale = min(window_width / logical_width, window_height / logical_height)
    out_w = max(1, int(logical_width * scale))
    out_h = max(1, int(logical_height * scale))
    x = (window_width - out_w) // 2
    y = (window_height - out_h) // 2
    return (x, y, out_w, out_h), scale


def interface_layout(window_width, window_height, world_width=WORLD_WIDTH,
                     world_height=WORLD_HEIGHT,
                     top_height=HUD_TOP_HEIGHT, bottom_height=HUD_BOTTOM_HEIGHT):
    """Compute world/interface rectangles for a window size.

    Interface bands are reserved at native resolution at the top and bottom.
    The complete level is fitted into the remaining gameplay area, preserving
    its aspect ratio and centering it.  Wide windows expose side gutters that
    can host native-resolution communication panels instead of empty bars.
    """
    window_width = max(1, int(window_width))
    window_height = max(1, int(window_height))
    # Wide windows put the communication feed in a side gutter, so the bottom
    # band only needs room for the prompt and wrapped controls.  Narrow windows
    # keep the feed at the bottom and reserve a taller band for it.
    side_panels = window_width >= WIDE_WINDOW_MIN_WIDTH
    if side_panels:
        bottom_height = WIDE_HUD_BOTTOM_HEIGHT
    top_height = min(top_height, max(1, window_height // 3))
    bottom_height = min(bottom_height, max(1, window_height // 3))
    game_y = top_height
    game_h = max(1, window_height - top_height - bottom_height)
    world_rect, scale = fit_viewport(window_width, game_h, world_width, world_height)
    wx, wy, ww, wh = world_rect
    # Center the world inside the gameplay band vertically.
    wy = game_y + max(0, (game_h - wh) // 2)
    world_rect = (wx, wy, ww, wh)
    gutter_left = wx
    gutter_right = max(0, window_width - (wx + ww))
    return {
        "window": (window_width, window_height),
        "top_rect": (0, 0, window_width, top_height),
        "game_rect": (0, game_y, window_width, game_h),
        "bottom_rect": (0, window_height - bottom_height, window_width, bottom_height),
        "world_rect": world_rect,
        "scale": scale,
        "gutter_left": gutter_left,
        "gutter_right": gutter_right,
        "side_panels": side_panels,
        "side_rect": (wx + ww, wy, gutter_right, wh) if gutter_right >= gutter_left
                     else (0, wy, gutter_left, wh),
    }


def wrap_text(text, font, max_width):
    """Wrap ``text`` into lines no wider than ``max_width`` pixels."""
    max_width = max(1, int(max_width))
    lines = []
    current = ""
    for word in str(text).split():
        trial = f"{current} {word}".strip()
        if current and font.size(trial)[0] > max_width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines or [""]


def draw_fit(surface, text, x, y, font, color, max_width):
    """Draw a single line, eliding with '...' if it would overflow."""
    text = str(text)
    max_width = max(1, int(max_width))
    if font.size(text)[0] <= max_width:
        rendered = font.render(text, True, color)
    else:
        ellipsis = "..."
        limit = max_width - font.size(ellipsis)[0]
        while text and font.size(text)[0] > limit:
            text = text[:-1]
        rendered = font.render(text + ellipsis, True, color)
    surface.blit(rendered, (x, y))
    return rendered.get_width()


def run(engine):
    pg.init()
    try:
        initial = (max(1, int(engine.level.world_width)),
                   max(1, int(engine.level.world_height)))
        screen = pg.display.set_mode(initial, pg.RESIZABLE)
        pg.display.set_caption(f"Liminal Loop | Horizontal Loop | {engine.level_name}")
        clock = pg.time.Clock()
        title_font = pg.font.Font(None, 26)
        small = pg.font.Font(None, 16)
        tiny = pg.font.Font(None, 14)

        sprite_bank = SpriteBank()
        ax_off, ay_off = sprite_bank.anchor_offset()
        anim_states = {aid: AnimationState() for aid in engine.agent_ids}
        last_attempt = engine.attempt_number
        last_level_id = engine.level.id
        sprite_scale_cache = {}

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
        while running:
            dt = clock.tick(60) / 1000.0
            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    running = False
                elif ev.type == pg.VIDEORESIZE:
                    screen = pg.display.set_mode((max(1, ev.w), max(1, ev.h)), pg.RESIZABLE)
                elif ev.type == pg.KEYDOWN:
                    if ev.key == pg.K_ESCAPE:
                        running = False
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

            if engine.reset_pending:
                engine.reset_timer -= dt
                if engine.reset_timer <= 0:
                    engine.reset_pending = False
                    engine.reset_timer = 0.0

            window_w, window_h = screen.get_size()
            level = engine.level
            layout = interface_layout(window_w, window_h,
                                      level.world_width, level.world_height)
            wx, wy, world_vw, world_vh = layout["world_rect"]
            scale = layout["scale"]

            def to_screen(rx, ry):
                return int(wx + rx * scale), int(wy + ry * scale)

            def srect(rx, ry, rw, rh):
                return (int(wx + rx * scale), int(wy + ry * scale),
                        max(1, int(round(rw * scale))), max(1, int(round(rh * scale))))

            screen.fill(BG)

            # ---- World rendering (scaled to fit the gameplay area) ----
            pg.draw.rect(screen, (16, 19, 24), (wx, wy, world_vw, world_vh))
            grid_step = 64
            for gx in range(0, int(level.world_width) + grid_step, grid_step):
                sx, _ = to_screen(gx, 0)
                pg.draw.line(screen, BG_GRID, (sx, wy), (sx, wy + world_vh), 1)
            for gy in range(0, int(level.world_height) + grid_step, grid_step):
                _, sy = to_screen(0, gy)
                pg.draw.line(screen, BG_GRID, (wx, sy), (wx + world_vw, sy), 1)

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
                screen.fill(color, srect(x, y, rw, rh))
                pg.draw.line(screen, TERRAIN_EDGE, (sx, sy), (sx + int(rw * scale) - 1, sy), 2)
                pg.draw.rect(screen, (45, 52, 60), srect(x, y, rw, rh), 1)

            for plate in getattr(level, "pressure_plates", []) or []:
                px, py, pw, ph = plate["rect"]
                active = engine.mechanism_state.get("pressure_plates", {}).get(plate.get("id"), False)
                p_col = (95, 195, 130) if active else (150, 120, 75)
                pad_h = max(4, int(ph) // 2) if active else int(ph)
                screen.fill(p_col, srect(px, py + ph - pad_h, pw, pad_h))
                pg.draw.rect(screen, (210, 215, 220), srect(px, py + ph - pad_h, pw, pad_h), 1)

            for rel in getattr(level, "release_mechanisms", []) or []:
                rx, ry, rw, rh = rel["rect"]
                active = engine.mechanism_state.get("releases", {}).get(rel.get("id"), False)
                r_col = (95, 185, 220) if active else (180, 95, 95)
                screen.fill(r_col, srect(rx, ry, rw, rh))
                pg.draw.rect(screen, (220, 225, 230), srect(rx, ry, rw, rh), 1)

            for door in getattr(level, "doors", []) or []:
                dx, dy, dw, dh = door["rect"]
                is_open = engine.mechanism_state.get("doors", {}).get(door.get("id"), "closed") == "open"
                if is_open:
                    pg.draw.rect(screen, (85, 150, 115), srect(dx, dy, dw, dh), 1)
                else:
                    screen.fill((140, 72, 72), srect(dx, dy, dw, dh))
                    pg.draw.rect(screen, (205, 125, 125), srect(dx, dy, dw, dh), 2)

            ex, ey, ew, eh = level.exit_region
            screen.fill((48, 56, 48), srect(ex, ey, ew, eh))
            pg.draw.rect(screen, EXIT_COLOR, srect(ex, ey, ew, eh), 2)

            if engine.attempt_number != last_attempt or engine.level.id != last_level_id:
                anim_states = {aid: AnimationState() for aid in engine.agent_ids}
                sprite_scale_cache.clear()
                last_attempt = engine.attempt_number
                last_level_id = engine.level.id
            for aid in engine.agent_ids:
                if aid not in anim_states:
                    anim_states[aid] = AnimationState()

            sprite_size = max(1, int(round(sprite_bank.display_size * scale)))
            for aid in engine.agent_ids:
                body = engine.agents[aid]
                if body.exited:
                    continue
                bx, by = to_screen(body.x, body.y)
                anim = anim_states[aid]
                frame_name = anim.update(dt, body.vx, body.vy, body.grounded)
                surf = sprite_bank.get_surface(aid, frame_name, anim.facing)
                if surf is not None:
                    key = (aid, frame_name, anim.facing, sprite_size)
                    drawn = sprite_scale_cache.get(key)
                    if drawn is None:
                        drawn = surf if surf.get_width() == sprite_size else pg.transform.scale(
                            surf, (sprite_size, sprite_size))
                        sprite_scale_cache[key] = drawn
                    aox = int(round(ax_off * scale))
                    aoy = int(round(ay_off * scale))
                    screen.blit(drawn, (bx + int(body.width * scale / 2) - aox,
                                        by + int(body.height * scale) - aoy))
                else:
                    screen.fill(pg.Color(body.color), srect(body.x, body.y, body.width, body.height))

                if show_diag or show_geometry:
                    pg.draw.rect(screen, (255, 220, 90),
                                 srect(body.x, body.y, body.width, body.height), 1)

                if aid == scheduler.active_agent or aid == selected:
                    accent = CHAR_ACCENTS.get(aid, (255, 255, 255))
                    cx = bx + int(body.width * scale / 2)
                    pg.draw.polygon(screen, accent, [(cx, by - 6), (cx - 4, by - 12),
                                                     (cx + 4, by - 12)])
                label = tiny.render(body.name, True, CHAR_ACCENTS.get(aid, TEXT))
                screen.blit(label, (bx + int(body.width * scale / 2) - label.get_width() // 2,
                                    by - 26))

            fy = int(wy + level.fall_boundary * scale)
            pg.draw.line(screen, (180, 80, 80), (wx, fy), (wx + world_vw, fy), 1)

            if show_geometry:
                for aid in engine.agent_ids:
                    body = engine.agents[aid]
                    if body.exited:
                        continue
                    bx, by = to_screen(body.x, body.y)
                    pg.draw.rect(screen, (255, 0, 255),
                                 srect(body.x, body.y, body.width, body.height), 1)
                    coord = tiny.render(f"{aid} ({body.x:.0f},{body.y:.0f})", True, (255, 0, 255))
                    screen.blit(coord, (bx, by - 28))
                for i, rect in enumerate(level.platforms):
                    x, y, rw, rh = rect
                    pg.draw.rect(screen, (0, 255, 255), srect(x, y, rw, rh), 1)
                    pid = tiny.render(f"P{i} [{x:.0f},{y:.0f} {rw:.0f}x{rh:.0f}]", True, (0, 255, 255))
                    screen.blit(pid, (int(wx + x * scale), int(wy + y * scale) - 14))
                pg.draw.rect(screen, (255, 255, 0), srect(*level.exit_region), 1)
                pg.draw.line(screen, (255, 0, 0), (wx, fy), (wx + world_vw, fy), 2)

            if engine.completed or engine.failed:
                msg = small.render("LEVEL COMPLETE" if engine.completed else "FAILED (out of bounds)",
                                   True, EXIT_COLOR if engine.completed else (220, 100, 100))
                screen.blit(msg, (wx + (world_vw - msg.get_width()) // 2,
                                  wy + (world_vh - msg.get_height()) // 2))

            # ---- Interface rendering (native window resolution) ----
            top_x = 10
            top_w = window_w - 20
            draw_fit(screen, f"Horizontal Loop - {engine.level_name}", top_x, 6,
                     title_font, TEXT, top_w)
            draw_fit(screen, f"Session: {session_mode_label(engine, mode)}", top_x, 38,
                     small, CHAR_ACCENTS["overseer"], top_w)
            selected_name = engine.agents[selected].name if selected in engine.agents else str(selected)
            draw_fit(screen, f"Selected: {selected_name}   Tick: {engine.tick_count}   "
                             f"Exited: {len(engine.exited)}/{len(engine.agent_ids)}   "
                             f"Attempt: {engine.attempt_number}   Failed: {engine.failed_attempts}",
                     top_x, 58, small, DIM, top_w)
            draw_fit(screen, f"Sched: {'RUN' if scheduler.running else 'PAUSE'}   "
                             f"Decisions: {scheduler.decision_count}   "
                             f"TotalDec: {engine.total_decisions}   "
                             f"AttemptDec: {engine.decisions_this_attempt}   "
                             f"Current: {scheduler.active_agent or '-'}   "
                             f"Action: {scheduler.current_action}",
                     top_x, 76, small, DIM, top_w)
            if selected in engine.agents:
                b = engine.agents[selected]
                draw_fit(screen, f"pos=({b.x:.1f},{b.y:.1f}) vel=({b.vx:.1f},{b.vy:.1f}) "
                                 f"grounded={b.grounded}", top_x, 94, small, DIM, top_w)
            mem_counts = "Mem (autonomous): " + ", ".join(
                f"{aid}:{len(mem.recent_actions)}/{len(mem.significant_movements)}/"
                f"{len(mem.shared_resets)}" for aid, mem in engine.agent_memories.items())
            if not engine.agent_memories:
                mem_counts = "Mem (autonomous): none"
            draw_fit(screen, mem_counts, top_x, 112, small, DIM, top_w)

            side_lines = []
            if engine.last_failure_record is not None:
                fr = engine.last_failure_record
                side_lines.append(f"Last reset: attempt {fr.attempt_number} by {fr.failed_agent} "
                                  f"({fr.failure_reason})")
            if engine.last_outcome is not None:
                d = engine.last_outcome.to_dict() if hasattr(engine.last_outcome, "to_dict") else engine.last_outcome
                side_lines.append(f"Last: {d.get('agent')} {d.get('status')} "
                                  f"actual={d.get('actual_displacement'):.1f}")
            if getattr(scheduler, "pending", None) is not None:
                side_lines.append(f"Waiting for {getattr(scheduler, 'pending_agent', None) or 'agent'} "
                                  f"LLM response...")
            try:
                llm = engine.status().get("llm", {})
                side_lines.append(f"LLM req={llm.get('requests', 0)} ok={llm.get('successful', 0)} "
                                  f"tok={llm.get('total_tokens', 0)}")
            except Exception:
                pass
            if show_diag:
                mem = engine.agent_memories.get(selected)
                side_lines.append(f"Diagnostics: {selected} recent_actions="
                                  f"{len(mem.recent_actions) if mem is not None else 0} "
                                  f"shared={len(mem.shared_resets) if mem is not None else 0} "
                                  f"attempts={len(engine.attempt_history)}")

            bottom_x, bottom_y, bottom_w, bottom_h = layout["bottom_rect"]
            conv_lines = []
            msgs = list(engine.conversation)[-4:]
            for m in msgs:
                sender = str(m.get("sender", "?"))
                text = str(m.get("text", m.get("content", "")))
                conv_lines.append((f"{sender}: {text}", sender.lower()))

            if layout["side_panels"]:
                sx, sy, sw, sh = layout["side_rect"]
                sx += 8
                sw = max(1, sw - 16)
                y = sy + 8
                draw_fit(screen, "Communication", sx, y, small, CHAR_ACCENTS["system"], sw)
                y += 18
                for line, sender in conv_lines:
                    for wrapped in wrap_text(line, tiny, sw):
                        if y + 14 > sy + sh:
                            break
                        draw_fit(screen, wrapped, sx, y, tiny,
                                 CHAR_ACCENTS.get(sender, DIM), sw)
                        y += 14
                y += 6
                for line in side_lines:
                    for wrapped in wrap_text(line, tiny, sw):
                        if y + 14 > sy + sh:
                            break
                        draw_fit(screen, wrapped, sx, y, tiny, DIM, sw)
                        y += 14
            else:
                y = bottom_y + 4
                for line, sender in conv_lines[:2]:
                    draw_fit(screen, line, 10, y, tiny, CHAR_ACCENTS.get(sender, DIM), window_w - 20)
                    y += 14
                for line in side_lines[:2]:
                    draw_fit(screen, line, 10, y, tiny, DIM, window_w - 20)
                    y += 14

            prompt_y = bottom_y + bottom_h - 44
            if text_mode:
                draw_fit(screen, f"Overseer> {text_input}", 10, prompt_y,
                         small, TEXT, window_w - 20)
            elif getattr(scheduler, "waiting_for_human", False):
                draw_fit(screen, "OVERSEER TURN: Enter action or press Space/N to pass/step",
                         10, prompt_y, small, CHAR_ACCENTS["overseer"], window_w - 20)

            controls = ("M auto/manual  Space pause/resume  N single step  Arrows/A-D manual  "
                        "Up/W jump  R restart attempt  Shift+R new session  "
                        "I diagnostics  G geometry  T overseer text  Esc quit")
            control_lines = wrap_text(controls, tiny, window_w - 20)
            cy = window_h - 14 - (len(control_lines) - 1) * 14
            for line in control_lines:
                draw_fit(screen, line, 10, cy, tiny, DIM, window_w - 20)
                cy += 14

            if show_inspector:
                info = engine.inspect_agent(inspector_agent)
                px = min(window_w - 320, max(0, window_w // 2))
                py = layout["game_rect"][1] + 8
                panel_lines = [f"Inspector: {inspector_agent}"]
                panel_lines.append(f"mode={info.get('controller_mode')} provider={info.get('provider')}")
                panel_lines.append(f"pos={info.get('position')} vel={info.get('velocity')}")
                panel_lines.append(f"exited={info.get('exited')} oob={info.get('out_of_bounds')}")
                panel_lines.append(f"req={info.get('request_count')} ok={info.get('successful_requests')}")
                panel_lines.append(f"tokens={info.get('total_tokens')} latency={info.get('latest_latency')}")
                for i, line in enumerate(panel_lines):
                    draw_fit(screen, line, px, py + i * 14, tiny, TEXT, window_w - px - 8)

            if engine.reset_pending:
                msg = small.render(f"Team restarting (attempt {engine.attempt_number})...",
                                   True, (220, 100, 100))
                screen.blit(msg, (wx + (world_vw - msg.get_width()) // 2,
                                  wy + world_vh // 2 - 20))

            pg.display.flip()

    finally:
        pg.quit()
