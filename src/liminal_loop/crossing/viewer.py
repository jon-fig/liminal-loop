"""Pygame side-view renderer for Horizontal Loop."""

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


def session_mode_label(engine, mode):
    """Return a single, unambiguous HUD label for the active participation mode.

    The participation axis (who is physically present / human-controlled) and
    the autonomy axis (manual stepping, offline controllers or LLM controllers)
    are independent; the label makes both explicit.
    """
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


def fit_viewport(window_width, window_height, logical_width=VIEWPORT_WIDTH,
                 logical_height=VIEWPORT_HEIGHT):
    """Return (dest_rect, scale) for a centered, aspect-preserving blit.

    The logical simulation viewport always keeps its 4:3 aspect ratio.  The
    destination is the largest such rectangle that fits inside the window;
    remaining space becomes letterbox bars.  Scaling is uniform on both axes.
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


def run(engine):
    pg.init()
    try:
        screen = pg.display.set_mode((VIEWPORT_WIDTH, VIEWPORT_HEIGHT), pg.RESIZABLE)
        pg.display.set_caption(f"Liminal Loop | Horizontal Loop | {engine.level_name}")
        # Render the entire scene (world + HUD) at a fixed logical resolution.
        # The logical surface is scaled uniformly to the window each frame,
        # preserving physics/world geometry and pixel-art crispness.
        surface = pg.Surface((VIEWPORT_WIDTH, VIEWPORT_HEIGHT))
        target = surface
        clock = pg.time.Clock()
        font = pg.font.Font(None, 20)
        small = pg.font.Font(None, 16)
        title = pg.font.Font(None, 28)

        sprite_bank = SpriteBank()
        ax_off, ay_off = sprite_bank.anchor_offset()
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
        while running:
            dt = clock.tick(60) / 1000.0
            for ev in pg.event.get():
                if ev.type == pg.QUIT:
                    running = False
                elif ev.type == pg.VIDEORESIZE:
                    # Resize the actual window; the logical surface is unchanged.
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
                    elif ev.key == pg.K_LEFT:
                        pass

            keys = pg.key.get_pressed()
            if mode == "manual" and selected in engine.agents:
                left = bool(keys[pg.K_LEFT] or keys[pg.K_a])
                right = bool(keys[pg.K_RIGHT] or keys[pg.K_d])
                engine.set_input(selected, left=left, right=right)
                # clear others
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

            # Draw into the fixed logical surface.  w/h are logical dimensions,
            # independent of the (possibly resized/maximized) window size.
            target = surface
            w, h = target.get_size()
            level = engine.level
            world_w = level.world_width
            focus_id = selected if selected in engine.agents else (
                scheduler.active_agent if scheduler.active_agent in engine.agents else None)
            if focus_id is None and engine.agents:
                focus_id = engine.agent_ids[0]
            if focus_id is not None:
                ax = engine.agents[focus_id].x
                half_width = engine.agents[focus_id].width / 2
                cam_x = ax + half_width - w / 2
            else:
                cam_x = 0.0
            cam_x = max(0.0, min(cam_x, max(0.0, world_w - w)))
            cam_y = 0.0

            target.fill(BG)

            # Sync animation states on attempt or level reset.
            if engine.attempt_number != last_attempt or engine.level.id != last_level_id:
                anim_states = {aid: AnimationState() for aid in engine.agent_ids}
                last_attempt = engine.attempt_number
                last_level_id = engine.level.id
            for aid in engine.agent_ids:
                if aid not in anim_states:
                    anim_states[aid] = AnimationState()

            def to_screen(rx, ry):
                return int(rx - cam_x), int(ry - cam_y)

            # Subtle institutional background grid.
            grid_step = 64
            first_gx = int(cam_x // grid_step) * grid_step
            for gx in range(first_gx, int(cam_x + w) + grid_step, grid_step):
                sx, _ = to_screen(gx, 0)
                pg.draw.line(target, BG_GRID, (sx, 0), (sx, h), 1)
            for gy in range(0, h, grid_step):
                pg.draw.line(target, BG_GRID, (0, gy), (w, gy), 1)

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
                pg.draw.rect(target, color, (sx, sy, int(rw), int(rh)))
                pg.draw.line(target, TERRAIN_EDGE, (sx, sy), (sx + int(rw) - 1, sy), 2)
                pg.draw.rect(target, (45, 52, 60), (sx, sy, int(rw), int(rh)), 1)

            # Cooperative mechanisms: pressure plates, release switches, doors.
            for plate in getattr(level, "pressure_plates", []) or []:
                px, py, pw, ph = plate["rect"]
                sx, sy = to_screen(px, py)
                active = engine.mechanism_state.get("pressure_plates", {}).get(plate.get("id"), False)
                p_col = (95, 195, 130) if active else (150, 120, 75)
                pad_h = max(4, int(ph) // 2) if active else int(ph)
                pg.draw.rect(target, p_col, (sx, sy + int(ph) - pad_h, int(pw), pad_h))
                pg.draw.rect(target, (210, 215, 220), (sx, sy + int(ph) - pad_h, int(pw), pad_h), 1)

            for rel in getattr(level, "release_mechanisms", []) or []:
                rx, ry, rw, rh = rel["rect"]
                sx, sy = to_screen(rx, ry)
                active = engine.mechanism_state.get("releases", {}).get(rel.get("id"), False)
                r_col = (95, 185, 220) if active else (180, 95, 95)
                pg.draw.rect(target, r_col, (sx, sy, int(rw), int(rh)))
                pg.draw.rect(target, (220, 225, 230), (sx, sy, int(rw), int(rh)), 1)

            for door in getattr(level, "doors", []) or []:
                dx, dy, dw, dh = door["rect"]
                sx, sy = to_screen(dx, dy)
                is_open = engine.mechanism_state.get("doors", {}).get(door.get("id"), "closed") == "open"
                if is_open:
                    pg.draw.rect(target, (85, 150, 115), (sx, sy, int(dw), int(dh)), 1)
                else:
                    pg.draw.rect(target, (140, 72, 72), (sx, sy, int(dw), int(dh)))
                    pg.draw.rect(target, (205, 125, 125), (sx, sy, int(dw), int(dh)), 2)

            ex, ey, ew, eh = level.exit_region
            sx, sy = to_screen(ex, ey)
            pg.draw.rect(target, (48, 56, 48), (sx, sy, int(ew), int(eh)))
            pg.draw.rect(target, EXIT_COLOR, (sx, sy, int(ew), int(eh)), 2)

            for aid in engine.agent_ids:
                body = engine.agents[aid]
                if body.exited:
                    continue
                bx, by = to_screen(body.x, body.y)
                anim = anim_states[aid]
                frame_name = anim.update(dt, body.vx, body.vy, body.grounded)
                surf = sprite_bank.get_surface(aid, frame_name, anim.facing)
                if surf is not None:
                    draw_x = int(bx + body.width / 2 - ax_off)
                    draw_y = int(by + body.height - ay_off)
                    target.blit(surf, (draw_x, draw_y))
                else:
                    color = pg.Color(body.color)
                    pg.draw.rect(target, color, (bx, by, int(body.width), int(body.height)))

                if show_diag or show_geometry:
                    pg.draw.rect(target, (255, 220, 90), (bx, by, int(body.width), int(body.height)), 1)

                if aid == scheduler.active_agent or aid == selected:
                    accent = CHAR_ACCENTS.get(aid, (255, 255, 255))
                    pg.draw.polygon(target, accent, [(bx + int(body.width // 2), by - 6),
                                                     (bx + int(body.width // 2) - 4, by - 12),
                                                     (bx + int(body.width // 2) + 4, by - 12)])
                label = small.render(body.name, True, CHAR_ACCENTS.get(aid, TEXT))
                target.blit(label, (bx + int(body.width // 2) - label.get_width() // 2, by - 26))

            fy = level.fall_boundary - cam_y
            pg.draw.line(target, (180, 80, 80), (0, int(fy)), (w, int(fy)), 1)

            target.blit(title.render(f"Horizontal Loop - {engine.level_name}", True, TEXT), (10, 8))
            # Distinct, unambiguous session label (participation + autonomy).
            target.blit(small.render(f"Session: {session_mode_label(engine, mode)}", True,
                                     CHAR_ACCENTS.get("overseer", TEXT)), (10, 36))
            status = (f"Selected: {engine.agents[selected].name if selected in engine.agents else selected}   "
                      f"Tick: {engine.tick_count}   Exited: {len(engine.exited)}/{len(engine.agent_ids)}   "
                      f"Attempt: {engine.attempt_number}   Failed: {engine.failed_attempts}")
            target.blit(small.render(status, True, DIM), (10, 52))
            sched = (f"Sched: {'RUN' if scheduler.running else 'PAUSE'}   Decisions: {scheduler.decision_count}   "
                     f"TotalDec: {engine.total_decisions}   AttemptDec: {engine.decisions_this_attempt}   "
                     f"Current: {scheduler.active_agent or '-'}   Action: {scheduler.current_action}")
            target.blit(small.render(sched, True, DIM), (10, 68))
            if selected in engine.agents:
                b = engine.agents[selected]
                info = f"pos=({b.x:.1f},{b.y:.1f}) vel=({b.vx:.1f},{b.vy:.1f}) grounded={b.grounded}"
                target.blit(small.render(info, True, DIM), (10, 84))
            # Memory counts are keyed by autonomous participants only.  The
            # human-controlled Overseer intentionally has no agent memory, so
            # iterate the memory mapping rather than all physical participants.
            mem_counts = "Mem (autonomous): " + ", ".join(
                f"{aid}:{len(mem.recent_actions)}/"
                f"{len(mem.significant_movements)}/{len(mem.shared_resets)}"
                for aid, mem in engine.agent_memories.items())
            if not engine.agent_memories:
                mem_counts = "Mem (autonomous): none"
            target.blit(small.render(mem_counts, True, DIM), (10, 100))
            if engine.last_failure_record is not None:
                fr = engine.last_failure_record
                reset_text = (f"Last reset: attempt {fr.attempt_number} by {fr.failed_agent} "
                              f"({fr.failure_reason})")
                target.blit(small.render(reset_text, True, DIM), (10, 116))
            if engine.last_outcome is not None:
                lo = engine.last_outcome
                d = lo.to_dict() if hasattr(lo, "to_dict") else lo
                outcome_text = f"Last: {d.get('agent')} {d.get('status')} actual={d.get('actual_displacement'):.1f}"
                target.blit(small.render(outcome_text, True, DIM), (10, 132))
            if engine.reset_pending:
                msg = small.render(f"Team restarting (attempt {engine.attempt_number})...", True, (220, 100, 100))
                target.blit(msg, (w // 2 - msg.get_width() // 2, h // 2 - 20))
            # Waiting status.
            if getattr(scheduler, "pending", None) is not None:
                pa = getattr(scheduler, "pending_agent", None) or "agent"
                wait_text = f"Waiting for {pa} LLM response..."
                target.blit(small.render(wait_text, True, (220, 180, 100)), (10, 148))
            # Token stats.
            try:
                llm = engine.status().get("llm", {})
                tstat = (f"LLM req={llm.get('requests',0)} ok={llm.get('successful',0)} "
                         f"tok={llm.get('total_tokens',0)}")
                target.blit(small.render(tstat, True, DIM), (10, 164))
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
                target.blit(small.render(line, True, msg_color), (10, conv_y + i * 15))
            if getattr(scheduler, "waiting_for_human", False):
                turn_banner = small.render(
                    "OVERSEER TURN: Enter action or press Space/N to pass/step", True, CHAR_ACCENTS["overseer"]
                )
                target.blit(turn_banner, (10, h - 58))
            if text_mode:
                prompt = small.render(f"Overseer> {text_input}", True, TEXT)
                target.blit(prompt, (10, h - 40))
            controls = ("M auto/manual  Space pause/resume  N single step  Arrows/A-D manual  Up/W jump  "
                        "R restart attempt  Shift+R new session  I diagnostics  T overseer text  Esc quit")
            target.blit(small.render(controls, True, DIM), (10, h - 20))

            if engine.completed:
                msg = small.render("LEVEL COMPLETE", True, EXIT_COLOR)
                target.blit(msg, (w // 2 - msg.get_width() // 2, h // 2))
            if engine.failed:
                msg = small.render("FAILED (out of bounds)", True, (220, 100, 100))
                target.blit(msg, (w // 2 - msg.get_width() // 2, h // 2))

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
                    target.blit(small.render(line, True, DIM), (10, panel_y + i * 14))

            # Geometry debug overlays.
            if show_geometry:
                for aid in engine.agent_ids:
                    body = engine.agents[aid]
                    if body.exited:
                        continue
                    bx, by = to_screen(body.x, body.y)
                    pg.draw.rect(target, (255, 0, 255), (bx, by, int(body.width), int(body.height)), 1)
                    coord = small.render(f"{aid} ({body.x:.0f},{body.y:.0f})", True, (255, 0, 255))
                    target.blit(coord, (bx, by - 28))
                for i, rect in enumerate(level.platforms):
                    x, y, rw, rh = rect
                    sx, sy = to_screen(x, y)
                    pg.draw.rect(target, (0, 255, 255), (sx, sy, int(rw), int(rh)), 1)
                    pid = small.render(f"P{i} [{x:.0f},{y:.0f} {rw:.0f}x{rh:.0f}]", True, (0, 255, 255))
                    target.blit(pid, (sx, sy - 14))
                ex, ey, ew, eh = level.exit_region
                sx, sy = to_screen(ex, ey)
                pg.draw.rect(target, (255, 255, 0), (sx, sy, int(ew), int(eh)), 1)
                fy = level.fall_boundary - cam_y
                pg.draw.line(target, (255, 0, 0), (0, int(fy)), (w, int(fy)), 2)

            # Developer inspector panel.
            if show_inspector:
                info = engine.inspect_agent(inspector_agent)
                px = w - 320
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
                    target.blit(small.render(line, True, TEXT), (px, py + i * 14))

            # Present: scale the logical frame uniformly into the window and
            # center it, with letterbox bars in the remaining space.  Default
            # pygame.scale uses nearest-neighbour sampling, keeping pixel art
            # crisp.  All world/HUD geometry was computed in logical space, so
            # terrain, mechanisms, sprites and overlays stay perfectly aligned.
            window_w, window_h = screen.get_size()
            dest, _ = fit_viewport(window_w, window_h, VIEWPORT_WIDTH, VIEWPORT_HEIGHT)
            screen.fill(BG)
            scaled = pg.transform.scale(surface, (dest[2], dest[3]))
            screen.blit(scaled, (dest[0], dest[1]))
            pg.display.flip()

    finally:
        pg.quit()