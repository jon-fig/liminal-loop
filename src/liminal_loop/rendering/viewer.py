"""Pygame Overseer console. Rendering reads state and input submits commands."""
from functools import lru_cache
from math import floor

import pygame as pg
from PIL import Image

from .inspector import ACCENT, DIM, INK, PANEL, RULE, TABS, Inspector, display_name, wrapped
from .terminal import TerminalPanel

BG = "#172425"


class Viewer:
    def __init__(self, engine):
        self.e = engine
        desktop = pg.display.get_desktop_sizes()[0]
        self.screen = pg.display.set_mode((min(1200, desktop[0]), min(734, desktop[1])), pg.RESIZABLE)
        pg.display.set_caption("Liminal Loop | Registry Annex")
        self.font = pg.font.Font(None, 21)
        self.small = pg.font.Font(None, 18)
        self.title = pg.font.Font(None, 32)
        self.inspector = Inspector(self.font, self.small)
        with Image.open(engine.map.atlas) as image:
            rgba = image.convert("RGBA")
            self.atlas = pg.image.frombytes(rgba.tobytes(), rgba.size, "RGBA").convert_alpha()
        m = engine.map
        self.static = pg.Surface((m.width*m.size, m.height*m.size))
        self.static.fill(BG)
        for layer in ("Floors", "Walls", "Furniture"):
            for i, gid in enumerate(m.layers[layer]):
                if gid:
                    self.static.blit(self.sprite(gid), (i%m.width*m.size, i//m.width*m.size))
        self.ids = list(engine.profiles)
        self.inspector.selected = set(self.ids)
        self.agent = self.ids[0]
        self.fov = self.help = self.debug = False
        self.message = ""
        self.target_index = 0
        self.terminal = None
        self.fade_start = None
        self.review_complete = False
        self.speech_text = None
        self.snapshot_path = "snapshots/dev-checkpoint.json"
        self.fit()

    @lru_cache(maxsize=64)
    def sprite(self, gid):
        m = self.e.map
        return self.atlas.subsurface(((gid-1)%m.columns*m.size, (gid-1)//m.columns*m.size, m.size, m.size))

    @property
    def area(self):
        w, h = self.screen.get_size()
        sidebar = min(392, w*2//5) if self.inspector.open else 0
        return pg.Rect(0, 52, max(1, w-sidebar), max(1, h-112))

    @property
    def panel(self):
        a = self.area
        return pg.Rect(a.right, a.y, self.screen.get_width()-a.w, a.h)

    @property
    def toggle_rect(self):
        return pg.Rect(self.screen.get_width()-110, 12, 98, 28)

    def fit(self):
        a = self.area
        w, h = self.static.get_size()
        self.scale = max(.15, min((a.w-16)/w, (a.h-16)/h, 1.5))
        self.center = pg.Vector2(w/2, h/2)

    def observation(self):
        return self.e.observe(self.agent)

    def nearby(self, view=None):
        if view is None:
            view = self.observation()
        return [obj for obj in view["objects"] if obj["near"]]

    def select(self, agent):
        self.agent = agent
        self.target_index = self.inspector.scroll = 0
        self.message = ""

    def manual(self, action):
        if self.agent in self.e.escaped:
            self.message = "This agent has escaped."
            return
        self.e.scheduler.pause()
        if self.e.movement:
            self.e.interrupt_move("Overseer took control")
        res = self.e.act(self.agent, action, manual=True)
        self.message = res.message
        if "content" in res.observation:
            if self.inspector.open:
                self.inspector.select_tab(TABS.index("Knowledge"))
            else:
                self.message = res.observation["content"]
        self.target_index = 0

    def open_terminal(self):
        self.e.scheduler.pause()
        self.terminal = TerminalPanel(self)
        self.help = False

    def toggle_inspector(self):
        self.inspector.open = not self.inspector.open
        self.fit()

    def key(self, k):
        e = self.e
        if self.speech_text is not None:
            if k == pg.K_ESCAPE:
                self.speech_text = None
            elif k == pg.K_BACKSPACE:
                self.speech_text = self.speech_text[:-1]
            elif k == pg.K_RETURN:
                self.message = e.overseer_speak(self.speech_text).message
                self.speech_text = None
            return
        if e.complete:
            if k in (pg.K_RETURN, pg.K_r):
                e.restart_experiment()
                self.fade_start = None
                self.review_complete = self.help = False
                self.select(self.ids[0])
                return
            if k == pg.K_i:
                self.review_complete = not self.review_complete
                self.inspector.open = True
                self.fit()
                return
            if not self.review_complete or k not in (pg.K_1, pg.K_2, pg.K_3, pg.K_TAB, pg.K_LEFTBRACKET,
                                                     pg.K_RIGHTBRACKET, pg.K_PAGEUP, pg.K_PAGEDOWN, pg.K_v, pg.K_HOME):
                return
        if self.terminal is not None:
            if k in (pg.K_t, pg.K_ESCAPE):
                self.message = self.terminal.message
                self.terminal = None
            else:
                self.terminal.key(k)
            return
        if k in (pg.K_1, pg.K_2, pg.K_3, pg.K_TAB):
            candidate = (self.ids[(self.ids.index(self.agent)+1)%len(self.ids)] if k == pg.K_TAB
                         else list(e.roster)[k-pg.K_1])
            if candidate in self.ids:
                self.select(candidate)
            else:
                self.message = f"{candidate.title()} is inactive."
        elif k in (pg.K_w, pg.K_s, pg.K_a, pg.K_d):
            dx, dy = {pg.K_w:(0,-1), pg.K_s:(0,1), pg.K_a:(-1,0), pg.K_d:(1,0)}[k]
            if pg.key.get_mods() & pg.KMOD_SHIFT:
                x, y = e.positions[self.agent]
                self.manual(dict(action="move_to", target=(x+dx, y+dy)))
            elif not e.move_overseer(dx, dy):
                self.message = "The Overseer cannot move there."
        elif k in (pg.K_e, pg.K_f, pg.K_q):
            near = self.nearby()
            if k == pg.K_q:
                self.target_index += 1
            elif near:
                obj = near[self.target_index%len(near)]
                if obj["kind"] == "terminal" and k == pg.K_f:
                    self.open_terminal()
                else:
                    self.manual(dict(action="inspect" if k == pg.K_e else "interact", object_id=obj["id"]))
                    if obj["kind"] == "terminal":
                        self.inspector.open = True
                        self.inspector.select_tab(TABS.index("Puzzle"))
                        self.fit()
            else:
                self.message = "No object within reach."
        elif k == pg.K_t:
            self.open_terminal()
        elif k == pg.K_c:
            self.speech_text = ""
            self.message = "Type a message for agents within hearing range."
        elif k == pg.K_F5:
            try: e.save_snapshot(self.snapshot_path); self.message = f"Saved {self.snapshot_path}"
            except (OSError, ValueError) as exc: self.message = str(exc)
        elif k == pg.K_F9:
            try: e.load_snapshot(self.snapshot_path); self.message = f"Loaded {self.snapshot_path}"
            except (OSError, ValueError) as exc: self.message = str(exc)
        elif k == pg.K_u:
            e.scheduler.pause()
            e.unlock()
            self.message = "Door locks released."
        elif k == pg.K_r:
            e.reset()
            self.message = "Office restored. Memories retained."
        elif k == pg.K_i:
            self.toggle_inspector()
        elif k in (pg.K_LEFTBRACKET, pg.K_RIGHTBRACKET):
            self.inspector.select_tab(self.inspector.tab + (1 if k == pg.K_RIGHTBRACKET else -1))
        elif k in (pg.K_PAGEUP, pg.K_PAGEDOWN):
            self.inspector.scroll += 8 if k == pg.K_PAGEDOWN else -8
        elif k == pg.K_v:
            self.fov = not self.fov
        elif k == pg.K_h:
            self.help = not self.help
        elif k == pg.K_F3:
            self.debug = not self.debug
        elif k == pg.K_SPACE:
            if e.scheduler.running or e.scheduler.single_step:
                e.scheduler.pause()
            else:
                e.scheduler.resume()
            self.message = ""
        elif k == pg.K_n:
            decision = e.scheduler.request_step()
            if decision:
                actor, result = decision
                self.message = f"{actor.capitalize()} · {result.message}"
        elif k == pg.K_HOME:
            self.fit()
        elif k in (pg.K_EQUALS, pg.K_PLUS, pg.K_MINUS):
            self.zoom(-1 if k == pg.K_MINUS else 1)

    def click(self, pos, button):
        if self.terminal is not None:
            if button == 1:
                self.terminal.click(pos)
            return
        if self.e.complete and not self.review_complete:
            return
        if button == 1 and self.toggle_rect.collidepoint(pos):
            self.toggle_inspector()
        elif self.inspector.open and self.panel.collidepoint(pos) and button == 1:
            if TABS[self.inspector.tab] == "Agents":
                for name, box in self.inspector.roster_buttons(self.panel, self.e):
                    if box.collidepoint(pos):
                        if not self.e.can_select_participants:
                            self.message = "Pause and finish the current operation first."
                        elif name:
                            self.inspector.selected.symmetric_difference_update([name])
                        elif self.inspector.selected:
                            active = [a for a in self.e.roster if a in self.inspector.selected]
                            self.e.restart_experiment(active)
                            self.ids = active
                            self.select(active[0])
                            self.review_complete = self.help = False
                            self.fade_start = None
                        else:
                            self.message = "Select at least one agent."
                        return
            selected = self.inspector.click(pos, self.panel, self.ids)
            if selected:
                self.select(selected)
        elif self.area.collidepoint(pos):
            local = self.center + (pg.Vector2(pos)-self.area.center)/self.scale
            tile = floor(local.x/self.e.map.size), floor(local.y/self.e.map.size)
            if button == 3:
                self.manual(dict(action="move_to", target=tile))
            elif button == 1:
                for agent, point in self.e.positions.items():
                    if point == tile and agent not in self.e.escaped:
                        self.select(agent)
                        break

    def wheel(self, amount, pos):
        if self.terminal is not None:
            return
        if self.inspector.open and self.panel.collidepoint(pos):
            self.inspector.scroll -= 3*amount
        else:
            self.zoom(amount)

    def text(self, value):
        if self.speech_text is not None:
            self.speech_text = (self.speech_text + value)[:400]

    def zoom(self, d):
        self.scale = max(.15, min(3, self.scale*1.2**d))

    def label(self, s, x, y, color=INK, font=None):
        self.screen.blit((font or self.font).render(str(s), True, color), (x, y))

    def draw(self):
        e, m, a = self.e, self.e.map, self.area
        s = self.screen
        s.fill(BG)
        if e.complete and not self.review_complete:
            if self.fade_start is None:
                self.fade_start = pg.time.get_ticks()
            fade = min(1.0, (pg.time.get_ticks()-self.fade_start)/850)
            if fade >= 1:
                self.draw_ending()
                pg.display.flip()
                return
        self.label("Liminal Loop", 14, 14, font=self.title)
        if s.get_width() >= 760:
            self.label("Registry Annex", 168, 21, DIM)
        run_state = "Running" if e.scheduler.running else "Paused"
        status = f"{run_state}   ·   Cycle {e.cycle}   ·   Decision {e.tick}"
        status_x = self.toggle_rect.left - 14 - self.small.size(status)[0]
        if status_x > 155:
            self.label(status, status_x, 21, ACCENT, self.small)
        pg.draw.rect(s, RULE, self.toggle_rect, border_radius=4)
        self.label("I   Inspector", self.toggle_rect.x+9, 19, INK, self.small)
        s.set_clip(a)
        extent = tuple(max(1, round(n*self.scale)) for n in self.static.get_size())
        if getattr(self, "extent", None) != extent:
            self.background = pg.transform.scale(self.static, extent)
            self.extent = extent
        origin = pg.Vector2(a.center)-self.center*self.scale
        s.blit(self.background, origin)
        unit = self.scale*m.size
        def rect(p):
            x, y = p
            left, top = round(origin.x+x*unit), round(origin.y+y*unit)
            return pg.Rect(left, top, round(origin.x+(x+1)*unit)-left, round(origin.y+(y+1)*unit)-top)

        view = self.observation()
        for k in e.objects:
            r = rect(m.fixtures[k].pos)
            if k in e.doors:
                gid = m.graphics["door_"+e.doors[k].value.lower()]
                s.blit(pg.transform.scale(self.sprite(gid), r.size), r)
                name = e.objects[k]["name"]
                if self.small.size(name)[0] > 4*unit:
                    name = name.removesuffix(" DOOR")
                tag = self.small.render(name, True, INK, PANEL)
                s.blit(tag, tag.get_rect(midbottom=r.midtop))
            else:
                pg.draw.circle(s, ACCENT, r.topright, max(3, int(unit*.13)))
        for i, (k, p) in enumerate(e.positions.items()):
            if k in e.escaped:
                continue
            r = rect(p)
            radius = max(4, int(unit*.34))
            if k == self.agent:
                pg.draw.circle(s, INK, r.center, radius+3, 2)
            pg.draw.circle(s, BG, r.center, radius+1)
            pg.draw.circle(s, e.profiles[k]["color"], r.center, radius)
            glyph = self.small.render(str(list(e.roster).index(k)+1), True, BG)
            s.blit(glyph, glyph.get_rect(center=r.center))
        r = rect(e.overseer_position)
        pg.draw.circle(s, "#f0c36a", r.center, max(5, int(unit*.42)))
        pg.draw.circle(s, "#442f18", r.center, max(2, int(unit*.30)), 2)
        glyph = self.small.render("O", True, "#442f18")
        s.blit(glyph, glyph.get_rect(center=r.center))
        if self.debug or self.fov:
            visible = set(view["tiles"])
            shade = pg.Surface((int(unit)+2, int(unit)+2), pg.SRCALPHA)
            shade.fill((9, 19, 22, 177))
            light = shade.copy()
            light.fill((110, 222, 181, 34))
            for y in range(m.height):
                for x in range(m.width):
                    p = (x, y)
                    r = rect(p)
                    if self.fov:
                        s.blit(light if p in visible else shade, r, (0, 0, r.w, r.h))
                    if self.debug and m.tile("Collision", p):
                        pg.draw.rect(s, "#ce947f", r, 1)
        s.set_clip(None)
        if self.inspector.open:
            self.inspector.draw(s, self.panel, e, self.agent, view)

        near = self.nearby(view)
        target = f'    E/F  {near[self.target_index%len(near)]["name"]}' if near else ""
        location = f'{display_name(view["room"])}  {view["position"]}{target}'
        if self.agent in e.escaped:
            record = e.escaped[self.agent]
            location = f'Escaped through the {record["exit"]} door at decision {record["decision"]}'
        self.label(f'{self.agent.capitalize()}  ·  {location}', 14, a.bottom+7, e.profiles[self.agent]["color"])
        hint = "WASD  Overseer     Shift+WASD  Agent     C  Speak     Space  Run/pause     N  Step     F5/F9  Save/load"
        if e.scheduler.pending_actor:
            actor = e.scheduler.pending_actor
            hint = f'{actor.title()} · {e.scheduler.diagnostics(actor)["state"]}    Space cancels'
        elif self.review_complete:
            hint = "I   Return to completion screen"
        else:
            hint = self.message or hint
        self.label(e.scheduler.error or hint, 14, a.bottom+33, DIM, self.small)
        if self.speech_text is not None:
            pg.draw.rect(s, PANEL, (14, a.bottom-36, max(250, a.w-28), 28), border_radius=4)
            self.label("Say: " + self.speech_text + "▏", 22, a.bottom-32, INK, self.small)
        if self.help:
            self.draw_help()
        if self.terminal is not None:
            self.terminal.draw()
        if e.complete and not self.review_complete:
            curtain = pg.Surface(s.get_size())
            curtain.set_alpha(round(255*fade))
            s.blit(curtain, (0, 0))
        pg.display.flip()

    def draw_ending(self):
        self.screen.fill("#080d0e")
        stats = self.e.summary()
        places, usage = stats["placements"], stats["llm"]
        lines = [(self.title, "LIMINAL LOOP", INK), (self.font, "CYCLE COMPLETE", ACCENT),
                 (self.font, f'{stats["cycle"]} cycles   ·   {stats["tick"]} agent decisions', INK),
                 (self.font, f'{places["correct"]} correct placements   ·   {places["incorrect"]} incorrect', INK)]
        for agent in self.ids:
            escape = stats["escaped"][agent]
            lines.append((self.font, f'{agent.title()}   ·   {escape["exit"]} door   ·   '
                          f'cycle {escape["cycle"]}, decision {escape["decision"]}', self.e.profiles[agent]["color"]))
        if any("provider" in d for d in stats["agents"].values()):
            lines.extend([(self.small, f'{usage["requests"]} LLM requests   ·   {usage["usage_reports"]} usage reports', DIM),
                          (self.small, f'{usage["input_tokens"]} input   ·   {usage["output_tokens"]} output   ·   '
                           f'{usage["total_tokens"]} total reported tokens', DIM)])
        lines.append((self.small, "I   Inspect the office     Enter   Restart     Esc   Quit", ACCENT))
        w, h = self.screen.get_size()
        for i, (font, text, color) in enumerate(lines):
            glyph = font.render(text, True, color)
            self.screen.blit(glyph, glyph.get_rect(center=(w//2, (h-len(lines)*32)//2+16+i*32)))

    def draw_help(self):
        controls = (
            "1–3 / Tab   Select or cycle agent", "Click marker or name   Select agent",
            "WASD   Move Overseer     Shift+WASD   Move selected agent one tile",
            "Right-click floor   Route selected agent anywhere (manual override)",
            "C   Speak to agents in hearing range",
            "E / F   Inspect / interact     Q   Cycle target",
            "Space   Run or pause     N   Step one decision", "I   Inspector     [ / ]   Change tab",
            "Wheel over inspector or PgUp/PgDn   Scroll", "Arrows   Pan     Wheel over map or +/-   Zoom",
            "Home   Fit map     V   Sight     F3   Collision", "U   Release locks     R   Reset office",
            "T   Overseer terminal keyboard", "F5 / F9   Save / load checkpoint",
            "H   Close controls     Esc   Quit",
        )
        box = pg.Rect(10, 60, min(375, self.screen.get_width()-20), 0)
        lines = [line for control in controls for line in wrapped(self.font, control, box.w-24)]
        box.h = 46 + len(lines)*22
        pg.draw.rect(self.screen, PANEL, box)
        pg.draw.rect(self.screen, DIM, box, 1)
        self.label("Overseer controls", box.x+12, box.y+9, font=self.title)
        for i, line in enumerate(lines):
            self.label(line, box.x+12, box.y+42+i*22)


def run(engine):
    pg.init()
    try:
        viewer = Viewer(engine)
        clock = pg.time.Clock()
        while True:
            dt = clock.tick(30)/1000
            for ev in pg.event.get():
                if ev.type == pg.QUIT or (ev.type == pg.KEYDOWN and ev.key == pg.K_ESCAPE
                                           and viewer.terminal is None and viewer.speech_text is None):
                    return
                elif ev.type == pg.KEYDOWN:
                    viewer.key(ev.key)
                elif ev.type == pg.TEXTINPUT:
                    viewer.text(ev.text)
                elif ev.type == pg.MOUSEWHEEL:
                    viewer.wheel(ev.y, pg.mouse.get_pos())
                elif ev.type == pg.MOUSEBUTTONDOWN:
                    viewer.click(ev.pos, ev.button)
                elif ev.type == pg.VIDEORESIZE:
                    viewer.fit()
            keys = pg.key.get_pressed()
            if viewer.terminal is None:
                viewer.center += pg.Vector2(keys[pg.K_RIGHT]-keys[pg.K_LEFT],
                                            keys[pg.K_DOWN]-keys[pg.K_UP])*300*dt/viewer.scale
            engine.scheduler.update(dt)
            viewer.draw()
    finally:
        engine.scheduler.close()
        pg.quit()
