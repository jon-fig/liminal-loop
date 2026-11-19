"""Remote Overseer keyboard. It submits no agent actions."""
import pygame as pg

from ..simulation.puzzle import LETTERS, MISTAKE_LIMIT, SLOTS
from .inspector import ACCENT, DIM, INK, PANEL, RULE, SELECTED


class TerminalPanel:
    def __init__(self, viewer):
        self.viewer = viewer
        self.slot = 0
        self.message = ""

    def layout(self):
        screen = self.viewer.screen.get_rect()
        box = pg.Rect(0, 0, min(590, screen.w-24), 255)
        box.center = screen.center
        cell = (box.w-32)//SLOTS
        slots = [pg.Rect(box.x+16+i*cell, box.y+92, cell-2, 48) for i in range(SLOTS)]
        letters = [pg.Rect(box.x+16+i*52, box.y+152, 46, 30) for i in range(len(LETTERS))]
        return box, slots, letters

    def submit(self, letter):
        e = self.viewer.e
        cycle = e.cycle
        result = e.overseer_place(self.slot, letter)
        self.message = result.message
        if e.cycle != cycle:
            self.message += f"  Cycle {e.cycle} begins."
            self.slot = 0
        elif e.puzzle.status == "solved":
            self.message = "Display complete. Both exit locks released."
        elif result.ok:
            self.slot = next(i % SLOTS for i in range(self.slot+1, self.slot+SLOTS+1)
                             if i % SLOTS not in e.puzzle.correct)

    def key(self, k):
        if k in (pg.K_LEFT, pg.K_RIGHT):
            self.slot = (self.slot + (1 if k == pg.K_RIGHT else -1)) % SLOTS
        elif pg.key.name(k).upper() in LETTERS:
            self.submit(pg.key.name(k).upper())

    def click(self, pos):
        _, slots, letters = self.layout()
        for i, cell in enumerate(slots):
            if cell.collidepoint(pos):
                self.slot = i
        for letter, cell in zip(LETTERS, letters):
            if cell.collidepoint(pos):
                self.submit(letter)

    def draw(self):
        v = self.viewer
        state = v.e.puzzle.public()
        box, slots, letters = self.layout()
        pg.draw.rect(v.screen, PANEL, box, border_radius=4)
        pg.draw.rect(v.screen, DIM, box, 1, border_radius=4)
        v.label("Hangman Terminal", box.x+16, box.y+12, INK, v.title)
        v.label("Overseer keyboard", box.right-132, box.y+20, ACCENT, v.small)
        v.label(state["pattern"], box.x+16, box.y+48, ACCENT, v.title)
        v.label(f'{state["mistakes_remaining"]} mistakes left', box.right-132, box.y+56, INK)
        for i in range(MISTAKE_LIMIT):
            color = "#df8f70" if i < MISTAKE_LIMIT-state["mistakes_remaining"] else RULE
            pg.draw.rect(v.screen, color, (box.right-132+17*i, box.y+77, 13, 4))
        for i, cell in enumerate(slots):
            pg.draw.rect(v.screen, SELECTED if i == self.slot else RULE, cell)
            if i == self.slot:
                pg.draw.rect(v.screen, ACCENT, cell, 2)
            for text, font, dy in [(str(i), v.small, 12), (state["correct"].get(i, "_"), v.font, 32)]:
                glyph = font.render(text, True, INK)
                v.screen.blit(glyph, glyph.get_rect(center=(cell.centerx, cell.y+dy)))
        for letter, cell in zip(LETTERS, letters):
            pg.draw.rect(v.screen, RULE, cell, border_radius=3)
            glyph = v.font.render(letter, True, INK)
            v.screen.blit(glyph, glyph.get_rect(center=cell.center))
        v.label(self.message, box.x+16, box.y+197, ACCENT)
        v.label("Arrows or click select a slot. Type or click a letter. T / Esc closes.", box.x+16, box.y+227, DIM, v.small)
