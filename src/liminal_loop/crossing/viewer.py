"""Pygame side-view renderer for The Crossing."""

import pygame as pg

from .constants import VIEWPORT_HEIGHT, VIEWPORT_WIDTH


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

            # Draw.
            w, h = screen.get_size()
            level = engine.level
            world_w = level.world_width
            if mode == "manual" and selected in engine.agents:
                ax = engine.agents[selected].x
            elif scheduler.active_agent in engine.agents:
                ax = engine.agents[scheduler.active_agent].x
            else:
                ax = engine.agents[selected].x
            cam_x = ax + engine.agents[selected].width / 2 - w / 2 if selected in engine.agents else 0
            cam_x = max(0.0, min(cam_x, max(0.0, world_w - w)))
            cam_y = 0.0

            screen.fill(BG)

            def to_screen(rx, ry):
                return int(rx - cam_x), int(ry - cam_y)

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
                pg.draw.rect(screen, (60, 70, 62), (sx, sy, int(rw), int(rh)), 1)

            ex, ey, ew, eh = level.exit_region
            sx, sy = to_screen(ex, ey)
            pg.draw.rect(screen, EXIT_COLOR, (sx, sy, int(ew), int(eh)), 2)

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

            fy = level.fall_boundary - cam_y
            pg.draw.line(screen, (180, 80, 80), (0, int(fy)), (w, int(fy)), 1)

            screen.blit(title.render(f"{engine.scenario_name} - {engine.level_name}", True, TEXT), (10, 8))
            status = (f"Mode: {mode}   Participation: {getattr(engine, 'participation_mode', 'spectator')}   "
                      f"Selected: {engine.agents[selected].name if selected in engine.agents else selected}   "
                      f"Tick: {engine.tick_count}   Exited: {len(engine.exited)}/{len(engine.agent_ids)}   "
                      f"Attempt: {engine.attempt_number}   Failed: {engine.failed_attempts}")
            screen.blit(small.render(status, True, DIM), (10, 36))
            sched = (f"Sched: {'RUN' if scheduler.running else 'PAUSE'}   Decisions: {scheduler.decision_count}   "
                     f"TotalDec: {engine.total_decisions}   AttemptDec: {engine.decisions_this_attempt}   "
                     f"Current: {scheduler.active_agent or '-'}   Action: {scheduler.current_action}")
            screen.blit(small.render(sched, True, DIM), (10, 52))
            if selected in engine.agents:
                b = engine.agents[selected]
                info = f"pos=({b.x:.1f},{b.y:.1f}) vel=({b.vx:.1f},{b.vy:.1f}) grounded={b.grounded}"
                screen.blit(small.render(info, True, DIM), (10, 68))
            mem_counts = "Mem: " + ", ".join(
                f"{aid}:{len(engine.agent_memories[aid].recent_actions)}/"
                f"{len(engine.agent_memories[aid].significant_movements)}/"
                f"{len(engine.agent_memories[aid].shared_resets)}"
                for aid in engine.agent_ids)
            screen.blit(small.render(mem_counts, True, DIM), (10, 84))
            if engine.last_failure_record is not None:
                fr = engine.last_failure_record
                reset_text = (f"Last reset: attempt {fr.attempt_number} by {fr.failed_agent} "
                              f"({fr.failure_reason})")
                screen.blit(small.render(reset_text, True, DIM), (10, 100))
            if engine.last_outcome is not None:
                lo = engine.last_outcome
                d = lo.to_dict() if hasattr(lo, "to_dict") else lo
                outcome_text = f"Last: {d.get('agent')} {d.get('status')} actual={d.get('actual_displacement'):.1f}"
                screen.blit(small.render(outcome_text, True, DIM), (10, 116))
            if engine.reset_pending:
                msg = small.render(f"Team restarting (attempt {engine.attempt_number})...", True, (220, 100, 100))
                screen.blit(msg, (w // 2 - msg.get_width() // 2, h // 2 - 20))
            # Waiting status.
            if getattr(scheduler, "pending", None) is not None:
                pa = getattr(scheduler, "pending_agent", None) or "agent"
                wait_text = f"Waiting for {pa} LLM response..."
                screen.blit(small.render(wait_text, True, (220, 180, 100)), (10, 132))
            # Token stats.
            try:
                llm = engine.status().get("llm", {})
                tstat = (f"LLM req={llm.get('requests',0)} ok={llm.get('successful',0)} "
                         f"tok={llm.get('total_tokens',0)}")
                screen.blit(small.render(tstat, True, DIM), (10, 148))
            except Exception:
                pass
            # Conversation feed.
            conv_y = 164
            msgs = list(engine.conversation)[-5:]
            for i, m in enumerate(msgs):
                sender = m.get("sender", "?")
                text = m.get("text", m.get("content", ""))
                line = f"{sender}: {text}"
                if len(line) > 80:
                    line = line[:77] + "..."
                screen.blit(small.render(line, True, DIM), (10, conv_y + i * 14))
            if text_mode:
                prompt = small.render(f"Overseer> {text_input}", True, TEXT)
                screen.blit(prompt, (10, h - 40))
            controls = ("M auto/manual  Space pause/resume  N single step  Arrows/A-D manual  Up/W jump  "
                        "R restart attempt  Shift+R new session  I diagnostics  T overseer text  Esc quit")
            screen.blit(small.render(controls, True, DIM), (10, h - 20))

            if engine.completed:
                msg = small.render("LEVEL COMPLETE", True, EXIT_COLOR)
                screen.blit(msg, (w // 2 - msg.get_width() // 2, h // 2))
            if engine.failed:
                msg = small.render("FAILED (out of bounds)", True, (220, 100, 100))
                screen.blit(msg, (w // 2 - msg.get_width() // 2, h // 2))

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

            # Geometry debug overlays.
            if show_geometry:
                for aid in engine.agent_ids:
                    body = engine.agents[aid]
                    if body.exited:
                        continue
                    bx, by = to_screen(body.x, body.y)
                    pg.draw.rect(screen, (255, 0, 255), (bx, by, int(body.width), int(body.height)), 1)
                    coord = small.render(f"{aid} ({body.x:.0f},{body.y:.0f})", True, (255, 0, 255))
                    screen.blit(coord, (bx, by - 28))
                for i, rect in enumerate(level.platforms):
                    x, y, rw, rh = rect
                    sx, sy = to_screen(x, y)
                    pg.draw.rect(screen, (0, 255, 255), (sx, sy, int(rw), int(rh)), 1)
                    pid = small.render(f"P{i} [{x:.0f},{y:.0f} {rw:.0f}x{rh:.0f}]", True, (0, 255, 255))
                    screen.blit(pid, (sx, sy - 14))
                ex, ey, ew, eh = level.exit_region
                sx, sy = to_screen(ex, ey)
                pg.draw.rect(screen, (255, 255, 0), (sx, sy, int(ew), int(eh)), 1)
                fy = level.fall_boundary - cam_y
                pg.draw.line(screen, (255, 0, 0), (0, int(fy)), (w, int(fy)), 2)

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
                    screen.blit(small.render(line, True, TEXT), (px, py + i * 14))

            pg.display.flip()

    finally:
        pg.quit()