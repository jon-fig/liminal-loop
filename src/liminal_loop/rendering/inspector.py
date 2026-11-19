"""Read-only Overseer inspection. Only the Office tab combines multiple agents' data."""
import json
from dataclasses import asdict
from functools import lru_cache

import pygame as pg

PANEL = "#233133"
INK = "#e4e9da"
DIM = "#abc0b7"
ACCENT = "#e9c483"
RULE = "#405451"
SELECTED = "#3c5551"
TABS = ("Identity", "Perception", "Knowledge", "Memory", "Activity", "Office")


def display_name(identifier):
    return identifier.replace("_", " ").capitalize() if identifier else "Unassigned"


def event_text(event):
    prefix = f'C{event["cycle"]} · {event["tick"]}  '
    if event["kind"] == "entered_room":
        return prefix + "Entered " + display_name(event["room"])
    if event["kind"] == "read_document":
        return prefix + "Read " + event["object_id"]
    if event["kind"] == "speech":
        return prefix + f'{event["speaker"].capitalize()} said “{event["message"]}”'
    return prefix + str(event["message"])


def sections(engine, agent, view, tab):
    """Sections are built for display, never passed back into a controller."""
    profile = engine.profiles[agent]
    memory = engine.memory[agent]
    activity = engine.activity[agent]
    if tab == "Identity":
        traits = profile["personality"]
        return [
            ("Position", [f'{view["position"]}  ·  {display_name(view["room"])}']),
            ("Identity", [f'{profile["name"]}  ·  {profile["gender"]}']),
            ("Personality", [traits["summary"]]),
            ("Tendencies", traits["tendencies"]),
            ("Strengths", [", ".join(traits["strengths"])]),
            ("Weaknesses", [", ".join(traits["weaknesses"])]),
            ("Adaptability", [traits["adaptability"]]),
        ]
    if tab == "Perception":
        objects = [f'{o["name"]} · {o["kind"]} · {o["pos"]} · {o["distance"]} steps'
                   + (f' · {o["state"]}' if "state" in o else "") for o in view["objects"]]
        return [
            ("Visible agents", [f"{name.capitalize()}  ·  {pos}" for name, pos in view["agents"].items()]),
            ("Visible objects", objects),
            ("Known exits", [f"{name}  ·  {pos}" for name, pos in view["known_exits"].items()]),
            ("Current observation", [json.dumps(view, ensure_ascii=False)]),
        ]
    if tab == "Knowledge":
        return [
            ("Discovered documents", [f"{key} — {content}" for key, content in memory.documents.items()]),
            ("Known clues", [f"{key} — {clue}" for key, clue in memory.clues.items()]),
            ("Visited rooms", [display_name(room) for room in memory.visited_rooms]),
            ("Discovered objects", [f"{key}  ·  {pos}" for key, pos in memory.locations.items()]),
            ("Navigation", [f"{len(memory.visited_tiles)} tiles visited · {len(memory.walkable)} remembered as walkable"]),
        ]
    if tab == "Memory":
        return [
            ("Memories retained across resets", [event_text(event) for event in reversed(memory.entries)]),
            ("Recent events this cycle", [event_text(event) for event in reversed(engine.recent[agent])]),
        ]
    if tab == "Activity":
        return [
            ("Controller", [type(engine.controllers[agent]).__name__]),
            ("State", [activity.state]),
            ("Next scheduled agent", [engine.scheduler.next_agent.capitalize()]),
            ("Current destination", [str(activity.destination)] if activity.destination else []),
            ("Last requested action", [json.dumps(activity.last_action)] if activity.last_action else []),
            ("Last completed result", [json.dumps(asdict(activity.last_result))] if activity.last_result else []),
        ]
    conversation = []
    for event in reversed(engine.conversation):
        conversation.append(event_text(event))
        listeners = ", ".join(a.capitalize() for a in event["listeners"])
        conversation.append(f"Heard by {listeners}" if listeners else "No listeners")
    return [
        ("Conversation · all agents", conversation),
        ("Doors", [f'{engine.objects[k]["name"]}  ·  {v.value}' for k, v in engine.doors.items()]),
        ("Documents on the floor", [f'{info["name"]}  ·  {engine.map.fixtures[k].pos}\n{info["content"]}'
                                    for k, info in engine.objects.items() if "content" in info]),
        ("Floor log", [f'C{ev["cycle"]} · {ev["tick"]}  {ev["agent"] or "Office"}  {ev["event"]}'
                       for ev in reversed(engine.events)]),
    ]


@lru_cache(maxsize=256)
def wrapped(font, text, width):
    """Wrap to measured pixels, including identifiers longer than the panel."""
    lines = []
    for paragraph in text.splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            joined = f"{line} {word}" if line else word
            if font.size(joined)[0] <= width:
                line = joined
                continue
            if line:
                lines.append(line)
            line = ""
            for char in word:
                if line and font.size(line + char)[0] > width:
                    lines.append(line)
                    line = ""
                line += char
        lines.append(line)
    return lines


class Inspector:
    def __init__(self, font, small):
        self.font = font
        self.small = small
        self.tab = 0
        self.scroll = 0
        self.open = True

    def select_tab(self, index):
        self.tab = index % len(TABS)
        self.scroll = 0

    @staticmethod
    def buttons(rect, count, top, columns):
        return [pg.Rect(rect.x + 8 + (i % columns)*(rect.w-16)//columns,
                        rect.y + top + 26*(i//columns),
                        (rect.w-16)//columns - 2, 24) for i in range(count)]

    def click(self, pos, rect, ids):
        for i, box in enumerate(self.buttons(rect, len(ids), 27, len(ids))):
            if box.collidepoint(pos):
                self.scroll = 0
                return ids[i]
        for i, box in enumerate(self.buttons(rect, len(TABS), 59, 3)):
            if box.collidepoint(pos):
                self.select_tab(i)
        return None

    def draw(self, screen, rect, engine, agent, view):
        screen.set_clip(rect)
        screen.fill(PANEL, rect)
        screen.blit(self.small.render("OVERSEER INSPECTOR", True, DIM), (rect.x+10, rect.y+8))
        ids = list(engine.profiles)
        def button(box, title, selected, color):
            pg.draw.rect(screen, SELECTED if selected else RULE, box, border_radius=3)
            label = self.small.render(title, True, color)
            screen.blit(label, label.get_rect(center=box.center))
            if selected:
                pg.draw.line(screen, color, box.bottomleft, box.bottomright, 2)

        for i, box in enumerate(self.buttons(rect, len(ids), 27, len(ids))):
            profile = engine.profiles[ids[i]]
            button(box, f'{i+1}  {profile["name"]}', ids[i] == agent, profile["color"])
        for i, box in enumerate(self.buttons(rect, len(TABS), 59, 3)):
            button(box, TABS[i], i == self.tab, INK)

        body = pg.Rect(rect.x+12, rect.y+122, max(1, rect.w-24), max(1, rect.h-132))
        screen.set_clip(body)
        lines = []
        for title, values in sections(engine, agent, view, TABS[self.tab]):
            lines.append((self.small, title.upper(), ACCENT))
            for value in values or ["None"]:
                lines.extend((self.font, line, INK) for line in wrapped(self.font, value, max(1, body.w-10)))
            lines.append((self.font, "", DIM))
        line_height = self.font.get_linesize() + 2
        page = max(1, body.h // line_height)
        limit = max(0, len(lines)-page)
        self.scroll = max(0, min(self.scroll, limit))
        for i, (font, line, color) in enumerate(lines[self.scroll:self.scroll+page]):
            screen.blit(font.render(line, True, color), (body.x, body.y+i*line_height))
        if limit:
            thumb = max(12, body.h * page // len(lines))
            y = body.y + (body.h-thumb)*self.scroll//limit
            pg.draw.rect(screen, DIM, (body.right-3, y, 3, thumb))
        screen.set_clip(None)
