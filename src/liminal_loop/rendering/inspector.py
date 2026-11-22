"""Read-only agent records and Overseer diagnostics."""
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
TABS = ("Identity", "Perception", "Knowledge", "Memory", "Activity", "Office", "Puzzle", "LLM", "Agents", "Prompt")


def display_name(identifier):
    return identifier.replace("_", " ").capitalize() if identifier else "Unassigned"


def event_text(event):
    prefix = f'C{event["cycle"]} · {event["tick"]}  '
    if event["kind"] == "entered_room":
        return prefix + "Entered " + display_name(event["room"])
    if event["kind"] == "read_document":
        return prefix + "Read " + event["object_id"]
    if event["kind"] == "placement":
        outcome = "accepted" if event["correct"] else "rejected"
        return prefix + f'Slot {event["slot"]} {outcome} {event["letter"]}'
    if event["kind"] == "speech":
        return prefix + f'{event["speaker"].capitalize()} said “{event["message"]}”'
    return prefix + str(event["message"])


def sections(engine, agent, view, tab):
    """Sections are built for display, never passed back into a controller."""
    profile = engine.profiles[agent]
    memory = engine.memory[agent]
    activity = engine.activity[agent]
    if tab == "Agents":
        return [(p["name"], [("Active" if a in engine.profiles else "Inactive"), p["personality"]["summary"]])
                for a, p in engine.roster.items()]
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
        objects = [f'{o["name"]} · {o["kind"]} · {"nearby" if o["near"] else "in view"}'
                   + (f' · {o["state"]}' if "state" in o else "") for o in view["objects"]]
        return [
            ("Room", [display_name(view["room"])]),
            ("Visible agents", [name.capitalize() for name in view["agents"]]),
            ("Visible objects", objects),
            ("Known exits", [display_name(name) for name in view["known_exits"]]),
        ]
    if tab == "Knowledge":
        return [
            ("Discovered documents", [f"{key} — {content}" for key, content in memory.documents.items()]),
            ("Known clues", [f"{key} — {clue}" for key, clue in memory.clues.items()]),
            ("Own terminal discoveries", [f'{s} · {l} · {"accepted" if ok else "rejected"}'
                                            for (s, l), ok in memory.placements.items()]),
            ("Slots seen on inspection", [f'{s} · {l}' for s, l in memory.inspected_slots.items()]),
            ("Visited rooms", [display_name(room) for room in memory.visited_rooms]),
            ("Discovered objects", [key.replace("_", " ").title() for key in memory.locations]),
        ]
    if tab == "Memory":
        return [
            ("Memories retained across resets", [event_text(event) for event in reversed(memory.entries)]),
            ("Recent events this cycle", [event_text(event) for event in reversed(engine.recent[agent])]),
            ("Remembered speech", [event_text(dict(kind="speech", **event)) for event in reversed(memory.heard)]),
        ]
    if tab == "Activity":
        attempts = engine.scheduler.diagnostics(agent).get("history", [])
        latest = attempts[-1] if attempts else {}
        return [
            ("Recent world activity", [f"T{event['tick']} · {event['summary']}"
                                        for event in reversed(engine.world_activity)]),
            ("Controller", [type(engine.controllers[agent]).__name__]),
            ("State", [activity.state]),
            ("Next scheduled agent", [(engine.scheduler.next_agent or "None").capitalize()]),
            ("Current destination", [str(activity.destination)] if activity.destination else []),
            ("Developer navigation diagnostics", [f'{len(memory.visited_tiles)} visited · {len(memory.observed_tiles)} observed · '
                                                    f'{len(memory.walkable)} walkable cells',
                                                   json.dumps(list(engine.goals[agent])[-4:])]),
            ("Last requested action", [json.dumps(activity.last_action)] if activity.last_action else []),
            ("Model dispatch to world", [f'Request {latest["sequence"]}, decision {latest["world_tick"]}'] if "world_tick" in latest else []),
            ("Last model attempt", [str(latest.get("category") or latest.get("status"))] if latest else []),
            ("Result ticks in latest model prompt", [f'Cycle {latest["cycle"]}: {latest["feedback_ticks"]}'] if latest else []),
            ("Recent world results", [json.dumps(r) for r in reversed(engine.recent_results[agent])]),
            ("Last completed result", [json.dumps(asdict(activity.last_result))] if activity.last_result else []),
        ]
    if tab == "Puzzle":
        p = engine.puzzle.public()
        return [
            ("Hangman Terminal", [p["pattern"], f'{p["status"].title()} · {p["mistakes_remaining"]} mistakes left',
                                  "T opens the Overseer keyboard."]),
            ("Exit doors", [f'{k.title()} · {state.value}' for k, state in engine.doors.items()]),
            ("Escaped", [f'{a.title()} · {r["exit"]} · cycle {r["cycle"]}, decision {r["decision"]}'
                         for a, r in engine.escaped.items()]),
            ("Correct slots", [f'{s} · {p["correct"][s]} · {a.title()}' for s, a in sorted(engine.placed_by.items())]),
            ("Recent attempts", [f'C{t["cycle"]} · {t["actor"].title()} · slot {t.get("slot", "–")} '
                                 f'{t.get("letter", "")} · {t["outcome"]}' for t in reversed(engine.attempts)]),
            ("Cycle records", [f'C{c["cycle"]} · {c["status"]} · {c["pattern"]}' for c in reversed(engine.cycle_history)]),
        ]
    if tab == "Prompt":
        diagnostics = engine.scheduler.diagnostics(agent)
        messages = diagnostics.get("prompt", [])
        if not messages:
            count = diagnostics.get("prompt_characters", 0)
            note = f"{count} characters exceeds the inspection limit." if count else "No request yet."
            return [("Last outbound prompt", [note])]
        system, _, identity = messages[0]["content"].partition("\nYour identity: ")
        observation = messages[1]["content"]
        sizes = sorted(((len(json.dumps(v, separators=(",", ":"), ensure_ascii=False)), k)
                        for k, v in json.loads(observation).items()), reverse=True)
        return [("Observation sections · characters", [f"{k} · {n}" for n, k in sizes]),
                (f"System rules · {len(system)} chars", [system]),
                (f"Identity · {len(identity)} chars", [identity]),
                (f"User observation · {len(observation)} chars", [observation]),
                ("Retry instruction", [m["content"] for m in messages[2:]])]
    if tab == "LLM":
        summary = engine.summary()
        g = summary["llm"]
        d = summary["agents"][agent]
        history = d.get("history", [])
        last = history[-1] if history else {}
        average = d.get("average")
        def reported(value):
            return "unreported" if value is None else str(value)

        latest_error = next((r for r in reversed(history) if r.get("http_status")), None)
        provider_error = []
        if latest_error:
            r = latest_error
            provider_error = [f'{r["agent"]} · HTTP {r["http_status"]} · {r.get("code") or r["category"]}',
                              r.get("request_id") or "Request ID unavailable",
                              r.get("provider_message") or r["explanation"], r["status"]]
        attempts = []
        for r in reversed(history):
            line = f'#{r["sequence"]} {r["agent"]} · {r["provider"]}/{r["model"]} · {r["status"]}'
            if r["latency"] is not None:
                line += f' · {r["latency"]:.2f}s'
            line += f' · {r["action"] or r["category"] or "pending"}'
            attempts.append(line)
            if "world_tick" in r:
                attempts.append(f'Schema passed · dispatched as decision {r["world_tick"]}')
            if r.get("http_status"):
                attempts.append(f'HTTP {r["http_status"]} · {r.get("code") or r["category"]} · {r.get("request_id") or "ID unavailable"}')
                attempts.append(r["explanation"])
            if r.get("finish_reason"):
                attempts.append(f'Finish · {r["finish_reason"]}')
            attempts.append(" / ".join(str(r[k]) if r[k] is not None else "–"
                                       for k in ("input_tokens", "output_tokens", "total_tokens")) + " in/out/total")
            if r.get("delay") or r.get("retry_after"):
                attempts.append(f'Retry delay {r.get("delay") or r["retry_after"]}s')
            attempts.extend(f'{k} · {v}' for k, v in r.get("limits", {}).items())
        return [
            ("Controller", [d["controller"], f'{d.get("provider", "Local")} · {d.get("model", "Deterministic")}']),
            ("Request state", [d["state"], f'Next request eligible in {d.get("wait_seconds", 0):.1f}s', f'Reasoning effort · {d.get("reasoning_effort", "unavailable")}']),
            ("Latest provider error", provider_error),
            ("Experiment", [f'{summary["active_count"]} active · {g["requests"]} requests · {g["provider_errors"]} provider errors',
                            f'{g["input_tokens"]} input · {g["output_tokens"]} output · {g["total_tokens"]} total',
                            f'{summary["elapsed_seconds"]:.0f}s elapsed · {summary["average_tpm"]:.0f} historical avg TPM']),
            ("Selected agent", [f'{d.get("requests",0)} attempted · {d.get("successful",0)} successful',
                                f'{d.get("failed",0)} failed · {d.get("cancelled",0)} cancelled',
                                f'{d.get("usage_reports",0)} usage reports · {d.get("total_tokens",0)} total',
                                f'{d.get("input_tokens",0)} input · {d.get("output_tokens",0)} output',
                                f'Average per reported success · {average:.1f}' if average is not None else "Average unavailable",
                                f'Last input/output · {reported(last.get("input_tokens"))} / {reported(last.get("output_tokens"))}',
                                f'Cached input · {reported(d.get("cached_tokens"))} · reasoning output · {reported(d.get("reasoning_tokens"))}',
                                f'{d.get("provider_errors",0)} provider errors · {d.get("invalid_responses",0)} invalid actions']),
            ("Last model action", [json.dumps(d["last_action"])] if d.get("last_action") else []),
            ("Recent errors", list(reversed(d.get("errors", [])))),
            ("Recent requests", attempts),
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

    @staticmethod
    def roster_buttons(rect, engine):
        top = 69 + 26*((len(TABS)+2)//3)
        boxes = Inspector.buttons(rect, len(engine.roster)+1, top, 1)
        return list(zip([*engine.roster, None], boxes))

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
            button(box, f'{list(engine.roster).index(ids[i])+1}  {profile["name"]}', ids[i] == agent, profile["color"])
        for i, box in enumerate(self.buttons(rect, len(TABS), 59, 3)):
            button(box, TABS[i], i == self.tab, INK)

        body_top = 69 + 26*((len(TABS)+2)//3)
        if TABS[self.tab] == "Agents":
            for name, box in self.roster_buttons(rect, engine):
                if name:
                    status = "active" if name in engine.profiles else "inactive"
                    label = f'[{"x" if name in self.selected else " "}] {name.title()} ({status})'
                else:
                    label = "Restart selected · clear all memories"
                button(box, label, False, INK if engine.can_select_participants else DIM)
            body_top += 104
        body = pg.Rect(rect.x+12, rect.y+body_top, max(1, rect.w-24), max(1, rect.h-body_top-10))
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
