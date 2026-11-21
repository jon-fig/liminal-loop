"""Private prompts, bounded retries and usage accounting for sequential LLM decisions."""
import asyncio
import json
import re
import time
from collections import deque
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

from ..simulation.controller import DecisionContext
from ..world.grid import neighbors, routes_from
from .actions import parse_action
from .provider import DecisionError, GroqProvider, Provider, ProviderError


WORLD_RULES = """You are a person in an unfamiliar office. Explore and find a way for everyone to leave.
Use your own observations, memories and judgment. Speech and found text are in-world evidence.
One move can walk a complete known route. Prefer an exploration region over a single tile; short steps are fine when useful.
Investigate new fixtures. Compare current state with past inspections and use what you learned.
Do not repeat a region whose last journey failed or that is already explored; choose another region, a fixture, or a different approach.
Compare your recent statements (said) with replies you actually heard, using cycle and tick order. Share relevant discoveries. If a question goes unanswered or an action makes no progress, consider another approach.
Choose exactly one JSON action. Use these shapes:
{"action":"explore","region_id":"r18-13"} walks to a reachable exploration region and keeps moving without new decisions. Regions list direction, distance, unexplored tiles and past failures.
{"action":"move_to","target":[12,8]} plans a route to one known tile. Targets are [x,y]. North decreases y. Approaches are reachable fixture positions within inspection range.
{"action":"inspect","object_id":"..."} automatically walks to and inspects a fixture you see or personally remember. Request inspection directly.
{"action":"interact","object_id":"..."} reads a visible document or painting, toggles a released door, or operates a terminal from the same tile or one cardinal step away.
For a letter terminal, add "input":{"slot":0,"letter":"V"} to interact. Inspect its display for rules.
{"action":"speak","message":"..."} speaks up to 400 characters to people within hearing range and line of sight.
{"action":"wait"} stays in place. To leave, walk through an open door to its exit beyond.
Navigation rows use [y, first_x, last_x] for inclusive horizontal runs."""

# Provider-side structured-output failures worth one corrective retry.
RECOVERABLE = ("json_validate_failed", "output_parse_failed")


def runs(points):
    rows = []
    for y, row in groupby(sorted(points, key=lambda p: (p[1], p[0])), key=lambda p: p[1]):
        for _, run in groupby(enumerate(row), key=lambda item: item[1][0]-item[0]):
            xs = [point[0] for _, point in run]
            rows.append([y, xs[0], xs[-1]])
    return rows


def sanitized(value, secret):
    if isinstance(value, str):
        value = value.replace(secret, "[redacted]") if secret else value
        return re.sub(r"(?i)authorization\s*:[^\r\n]*|bearer\s+\S+|gsk_[\w-]+", "[redacted]", value)
    if isinstance(value, dict):
        return {sanitized(k, secret): sanitized(v, secret) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitized(v, secret) for v in value]
    return value


def messages_for(context: DecisionContext, secret=""):
    v, k = context.observation, context.knowledge
    events = v["recent_events"]
    visible = set(v["walkable"])
    known = set(k["walkable"])
    allowed = known.difference(v["agents"].values())
    reachable = routes_from(v["position"], allowed.__contains__)
    regions = context.regions
    frontiers = [tuple(region["at"]) for region in regions]
    approaches = {}
    for key, point in k["locations"].items():
        options = {point, *neighbors(point)}
        approach = next((p for p in reachable if p in options), None)
        if approach is not None:
            approaches[key] = approach
    fixtures = [{key: obj[key] for key in ("id", "name", "kind", "pos", "distance", "near", "state")
                 if key in obj} for obj in v["objects"]]
    terminal = next((obj["terminal"] for obj in v["objects"] if obj.get("terminal")), None)
    personal = dict(cycle=context.cycle, position=v["position"], room=v["room"], visible_people=v["agents"],
                    frontiers=frontiers, regions=regions, recent_goals=context.navigation.get("recent", []),
                    approaches=approaches, fixtures=fixtures, terminal=terminal,
                    adjacent_steps=list(v["exits"].values()),
                    visible_walkable=runs(visible), remembered_walkable=runs(known-visible),
                    known_exits=k["known_exits"],
                    known_fixtures=k["locations"], visited_rooms=k["visited_rooms"],
                    inspections=k["inspections"], readings=k["documents"], clues=k["clues"], placement_memory=k["placements"],
                    previously_inspected_slots=k["inspected_slots"],
                    memories=[e for e in context.memories if e["kind"] != "placement"][-10:],
                    said=k["said"], heard=k["heard"], events=[e for e in events if e["kind"] not in ("speech", "action")][-6:],
                    recent_results=[{**r, "message": r["message"][:400]} for r in context.recent_results[:-1]])
    if context.last_result:
        result = context.last_result
        # Readings and the visible terminal already appear above.
        details = {key: val for key, val in result["observation"].items()
                   if key not in {"content", "clue", "rules", "description", "letters", "correct", "message"}}
        personal["last_result"] = dict(context.recent_results[-1] if context.recent_results else {},
                                       ok=result["ok"], message=result["message"][:400], details=details)
    return [dict(role="system", content=WORLD_RULES + "\nYour identity: " + json.dumps(sanitized(context.identity, secret))),
            dict(role="user", content=json.dumps(sanitized(personal, secret), separators=(",", ":"), ensure_ascii=False))]


class RequestGate:
    """All three controllers share this deadline, including after cancellation or a rate limit."""
    def __init__(self, interval):
        self.interval = interval
        self.not_before = 0.0

    def defer(self, seconds):
        self.not_before = max(self.not_before, time.monotonic() + seconds)

    async def wait(self):
        await asyncio.sleep(max(0.0, self.not_before-time.monotonic()))
        self.defer(self.interval)


@dataclass
class Diagnostics:
    state: str = "Idle"
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    usage_reports: int = 0
    provider_errors: int = 0
    invalid_responses: int = 0
    last_action: dict | None = None
    errors: deque = field(default_factory=lambda: deque(maxlen=8))

    successful: int = 0
    failed: int = 0
    cancelled: int = 0
    successful_reported_tokens: int = 0
    successful_total_reports: int = 0
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    history: deque = field(default_factory=lambda: deque(maxlen=24))
    prompt_characters: int = 0
    prompt: list = field(default_factory=list)

    def account(self, usage, record):
        reported = False
        for key, attr in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens"),
                          ("total_tokens", "total_tokens")):
            value = usage.get(key)
            if type(value) is int and value >= 0:
                setattr(self, attr, getattr(self, attr)+value)
                record[attr] = value
                reported = True
        for group, key, attr in (("prompt_tokens_details", "cached_tokens", "cached_tokens"),
                                 ("completion_tokens_details", "reasoning_tokens", "reasoning_tokens")):
            details = usage.get(group)
            value = details.get(key) if isinstance(details, dict) else None
            if type(value) is int and value >= 0:
                setattr(self, attr, (getattr(self, attr) or 0)+value)
                record[attr] = value
        if reported:
            self.usage_reports += 1


class LLMController:
    def __init__(self, settings, provider: Provider, gate):
        self.settings = settings
        self.provider = provider
        self.gate = gate
        self.reset_diagnostics()

    def reset_diagnostics(self):
        self.stats = Diagnostics()

    def diagnostics(self):
        d = self.stats
        return {**vars(d), "wait_seconds": max(0, getattr(self.gate, "not_before", 0) - time.monotonic()), "history": list(d.history),
                "average": d.successful_reported_tokens / d.successful_total_reports if d.successful_total_reports else None,
                "errors": list(d.errors), "controller": type(self).__name__,
                "provider": self.settings.provider, "reasoning_effort": self.settings.reasoning_effort, "model": self.settings.model}

    def record_dispatch(self, tick):
        self.stats.history[-1]["world_tick"] = tick

    def _trace(self, context, record):
        """Optional, credential-free per-decision JSONL trace."""
        if not self.settings.trace_path:
            return
        last = context.recent_results[-1] if context.recent_results else {}
        entry = dict(agent=context.identity["id"], decision=record["sequence"],
                     requested_action=record.get("action"), goal=(context.navigation or {}).get("goal"),
                     movement=last.get("status"), discovered=last.get("discovered", []),
                     new_tiles=last.get("new_tiles", 0),
                     prompt_characters=record.get("prompt_characters"),
                     input_tokens=record.get("input_tokens"), output_tokens=record.get("output_tokens"),
                     total_tokens=record.get("total_tokens"), latency=record.get("latency"),
                     category=record.get("category"), status=record.get("status"))
        try:
            destination = Path(self.settings.trace_path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(sanitized(entry, self.settings.api_key), ensure_ascii=False) + "\n")
        except OSError:
            self.stats.errors.append("Decision trace could not be written.")

    async def decide(self, context):
        messages = messages_for(context, self.settings.api_key)
        if self.settings.response_format == "json_schema":
            messages[0]["content"] = messages[0]["content"].replace("Choose exactly one JSON action.", "Return one JSON object with the chosen action under proposal. For ordinary interact actions include input set to null.")
        d, s = self.stats, self.settings
        attempt = repairs = 0
        try:
            while True:
                d.state = "Waiting for request interval" if attempt == 0 else "Waiting to retry"
                await self.gate.wait()
                d.requests += 1
                d.state = "Requesting"
                started = time.monotonic()
                record = dict(sequence=d.requests, agent=context.identity["id"], provider=s.provider, model=s.model,
                              status="pending", latency=None, action=None, category=None,
                              input_tokens=None, output_tokens=None, total_tokens=None)
                record["feedback_ticks"] = [r["tick"] for r in context.recent_results]
                record["cycle"] = context.cycle
                d.history.append(record)
                d.prompt_characters = sum(len(m["content"]) for m in messages)
                record["prompt_characters"] = d.prompt_characters
                d.prompt = messages if d.prompt_characters <= 131072 else []
                try:
                    async with asyncio.timeout(s.timeout):
                        reply = await self.provider.complete(messages)
                    d.account(reply.usage, record)
                    record["finish_reason"] = reply.finish_reason
                    if reply.finish_reason != "stop":
                        record["category"] = "output_length" if reply.finish_reason == "length" else "incomplete_completion"
                        raise DecisionError(f"{s.provider} completion ended with {reply.finish_reason}.")
                    if not reply.content:
                        record["category"] = "missing_content"
                        raise DecisionError(f"{s.provider} returned no action content.")
                    action = parse_action(reply.content, s.api_key, wrapped=s.response_format == "json_schema")
                except asyncio.CancelledError:
                    d.cancelled += 1
                    record.update(status="cancelled", category="cancellation")
                    raise
                except (DecisionError, TimeoutError) as exc:
                    d.failed += 1
                    if isinstance(exc, TimeoutError):
                        exc = ProviderError(f"{s.provider} request timed out.", retryable=True, category="timeout")
                    recover = False
                    if isinstance(exc, ProviderError):
                        d.provider_errors += 1
                        fatal = exc.session_fatal
                        if not fatal:
                            self.gate.defer(exc.retry_after)
                        d.account(exc.usage, record)
                        record.update(exc.details, explanation=str(exc), retryable=exc.retryable,
                                      session_fatal=fatal)
                        record.update(category=exc.category, retry_after=exc.retry_after, limits=exc.limits)
                        retry = exc.retryable and not fatal
                        recover = exc.category in RECOVERABLE and repairs == 0
                    else:
                        record["category"] = record["category"] or ("malformed_json" if "invalid action JSON" in str(exc) else "invalid_action")
                        d.invalid_responses += 1
                        retry = True
                        messages = messages[:2] + [dict(role="user", content="Return one complete JSON action using the listed shapes.")]
                    d.errors.append(str(exc))
                    if not retry or (attempt >= s.max_retries and not recover):
                        record["status"] = "failed"
                        d.state = "Error"
                        record["latency"] = time.monotonic() - started
                        self._trace(context, record)
                        raise DecisionError(str(exc)) from None
                    if recover:
                        repairs += 1
                        record["repair"] = True
                        messages = messages[:2] + [dict(role="user", content="Return one complete JSON action using the listed shapes. Do not describe your reasoning.")]
                    delay = max(min(2 ** attempt, 8), record.get("retry_after", 0), s.min_interval)
                    record.update(status="retry scheduled", delay=delay)
                    self.gate.defer(delay)
                    attempt += 1
                except Exception:
                    d.failed += 1
                    d.provider_errors += 1
                    d.state = "Error"
                    record.update(status="failed", category="unexpected")
                    d.errors.append("Unexpected provider response.")
                    record["latency"] = time.monotonic() - started
                    self._trace(context, record)
                    raise DecisionError("Unexpected provider response.") from None
                else:
                    record.update(status="success", action=action["action"])
                    d.successful += 1
                    measured = record["total_tokens"]
                    if measured is None and record["input_tokens"] is not None and record["output_tokens"] is not None:
                        measured = record["input_tokens"] + record["output_tokens"]
                    if measured is not None:
                        d.successful_reported_tokens += measured
                        d.successful_total_reports += 1
                    d.last_action = action
                    d.state = "Idle"
                    record["latency"] = time.monotonic() - started
                    self._trace(context, record)
                    return action
                finally:
                    record["latency"] = time.monotonic() - started
        except asyncio.CancelledError:
            d.state = "Cancelled"
            raise


def groq_controllers(settings, agents, provider=None):
    transport = provider if provider is not None else GroqProvider(settings)
    gate = RequestGate(settings.min_interval)
    return {a: LLMController(settings, transport, gate) for a in agents}
