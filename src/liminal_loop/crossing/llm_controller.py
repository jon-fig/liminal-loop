"""LLM controller for The Crossing: reuses existing provider infrastructure."""

import asyncio
import inspect
import json
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from ..llm.controller import Diagnostics, RequestGate
from ..llm.provider import DecisionError, GroqProvider, Provider, ProviderError
from ..llm.settings import Settings
from ..simulation.controller import DecisionError as SimDecisionError
from .actions import parse_crossing_action, MAX_SPEECH_LENGTH
from .constants import (
    COMMUNICATION_HISTORY_LIMIT,
    GRAVITY,
    JUMP_VELOCITY,
    MAX_FALL_SPEED,
    MAX_JUMP_DISTANCE,
    MAX_MESSAGE_LENGTH,
    MAX_WALK_DISTANCE,
    MOVE_SPEED,
)
from .observation import build_observation

# Reuse DecisionError from simulation controller for compatibility.
DecisionError = SimDecisionError

RECOVERABLE = ("json_validate_failed", "output_parse_failed")


def _load_identities():
    try:
        import json as _json
        from pathlib import Path as _Path
        root = _Path(__file__).resolve().parents[1]
        data = _json.loads((root / "config" / "agents.json").read_text())
        return data
    except Exception:
        return {}


DEFAULT_IDENTITIES = _load_identities()


def sanitized(value, secret=""):
    if isinstance(value, str):
        if secret:
            value = value.replace(secret, "[redacted]")
        import re
        return re.sub(r"(?i)authorization\s*:[^\r\n]*|bearer\s+\S+|gsk_[\w-]+", "[redacted]", value)
    if isinstance(value, dict):
        return {sanitized(k, secret): sanitized(v, secret) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitized(v, secret) for v in value]
    return value


def build_system_prompt(identity: dict, settings: Settings) -> str:
    name = identity.get("name", "Agent") if isinstance(identity, dict) else str(identity)
    personality = {}
    if isinstance(identity, dict):
        personality = identity.get("personality", {}) or {}
    summary = personality.get("summary", "") if isinstance(personality, dict) else ""
    tendencies = personality.get("tendencies", []) if isinstance(personality, dict) else []
    strengths = personality.get("strengths", []) if isinstance(personality, dict) else []
    weaknesses = personality.get("weaknesses", []) if isinstance(personality, dict) else []
    adaptability = personality.get("adaptability", "") if isinstance(personality, dict) else ""
    lines = []
    lines.append(f"You are {name}. {summary}")
    if tendencies:
        lines.append("Tendencies: " + "; ".join(tendencies))
    if strengths:
        lines.append("Strengths: " + "; ".join(strengths))
    if weaknesses:
        lines.append("Weaknesses: " + "; ".join(weaknesses))
    if adaptability:
        lines.append("Adaptability: " + adaptability)
    lines.append("")
    lines.append("You are in The Crossing, a side-view platforming level. All participating agents must reach the exit.")
    lines.append("Coordinate system: pixels, origin top-left, x increases right, y increases down.")
    lines.append("Shared objective: every agent reaches the exit region. If any agent falls into the pit/out of bounds, the whole team resets to starting positions; memory and recent communication persist across resets.")
    lines.append("Available actions (return JSON):")
    lines.append('- walk: {"action":"walk","direction":"left|right","distance":<pixels>,"speech":<optional string>}')
    lines.append('- jump: {"action":"jump","direction":"left|right|none","distance":<pixels>,"speech":<optional string>}')
    lines.append('- idle: {"action":"idle","speech":<optional string>}')
    lines.append(f"Movement distance limits: walk 1..{MAX_WALK_DISTANCE} px, jump 0..{MAX_JUMP_DISTANCE} px.")
    lines.append("Jump distance interpretation: horizontal speed = distance / 0.6 seconds, clamped to move speed 220 px/s. The requested jump distance is NOT a guaranteed landing coordinate; terrain, gravity, and collisions affect the actual landing.")
    lines.append(f"Physics: gravity {GRAVITY} px/s^2 downward, jump velocity {JUMP_VELOCITY} px/s, max fall speed {MAX_FALL_SPEED} px/s, move speed {MOVE_SPEED} px/s.")
    lines.append("Platforms/terrain are rectangles [x,y,width,height]. The pit lies between start and destination terrain; falling below the fall boundary (620 px) is out of bounds and triggers a shared reset.")
    lines.append("Jump requires grounded state. Walk/jump may include optional speech; speech becomes visible to all agents when the action is accepted.")
    lines.append("Communication capabilities: global shared channel; all agents receive recent messages. You may ask for or give advice.")
    lines.append("Memory retention: your private memory of recent actions, significant movements, and shared resets persists across attempts.")
    lines.append("Required structured response format: a single JSON object with action and parameters, optional speech. Do not include explanations outside JSON.")
    lines.append("Do not teleport, set coordinates, bypass collision, or modify others.")
    return "\n".join(lines)


def build_messages(observation: dict, settings: Settings, secret: str = "") -> list:
    agent_id = observation.get("agent", "")
    identity = DEFAULT_IDENTITIES.get(agent_id, {"name": observation.get("name", agent_id)})
    system = build_system_prompt(identity, settings)
    # Compact observation: keep as-is (already compact) but ensure bounded messages.
    obs_copy = dict(observation)
    # Limit communication messages.
    for key in ("recent_messages", "communication", "messages", "conversation"):
        if key in obs_copy and isinstance(obs_copy[key], list):
            obs_copy[key] = obs_copy[key][-COMMUNICATION_HISTORY_LIMIT:]
    personal = sanitized(obs_copy, secret)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(personal, separators=(",", ":"), ensure_ascii=False)},
    ]


# Back-compat helpers/aliases.
def messages_for(observation, settings=None, secret=""):
    if settings is None:
        settings = Settings()
    return build_messages(observation, settings, secret)

def crossing_messages_for(observation, settings=None, secret=""):
    return messages_for(observation, settings, secret)

def build_prompt(observation, settings=None, secret=""):
    return messages_for(observation, settings, secret)

def construct_prompt(observation, settings=None, secret=""):
    return messages_for(observation, settings, secret)

def build_system_prompt_text(identity=None, settings=None):
    if identity is None:
        identity = {}
    if settings is None:
        settings = Settings()
    return build_system_prompt(identity, settings)


class CrossingLLMController:
    def __init__(self, settings: Settings, provider: Provider = None, gate: RequestGate = None,
                 identities: Optional[dict] = None, **kwargs):
        self.settings = settings
        self.provider = provider if provider is not None else GroqProvider(settings)
        self.gate = gate if gate is not None else RequestGate(settings.min_interval)
        self.identities = identities if identities is not None else DEFAULT_IDENTITIES
        self.stats = Diagnostics()
        self.max_requests = None
        self.max_tokens = None
        self.request_budget = None
        self.token_budget = None
        self.reset_diagnostics()

    # Alias constructor params.
    @classmethod
    def from_settings(cls, settings, provider=None, gate=None, identities=None):
        return cls(settings, provider, gate, identities)

    def reset_diagnostics(self):
        self.stats = Diagnostics()

    def diagnostics(self):
        d = self.stats
        return {**vars(d), "wait_seconds": max(0, getattr(self.gate, "not_before", 0) - time.monotonic()),
                "history": list(d.history), "errors": list(d.errors),
                "controller": type(self).__name__, "provider": self.settings.provider,
                "model": self.settings.model}

    async def decide(self, observation):
        # Accept either observation dict or object with .to_dict
        if hasattr(observation, "to_dict"):
            observation = observation.to_dict()
        if not isinstance(observation, dict):
            observation = {"agent": "jay", "position": [0, 0]}
        agent_id = observation.get("agent", "")
        identity = self.identities.get(agent_id, {"name": observation.get("name", agent_id)})
        messages = build_messages(observation, self.settings, self.settings.api_key)
        d, s = self.stats, self.settings
        attempt = 0
        repairs = 0
        try:
            while True:
                limit = self.max_requests if self.max_requests is not None else self.request_budget
                if limit is not None and d.requests >= limit:
                    raise DecisionError("Request budget exhausted.")
                tlimit = self.max_tokens if self.max_tokens is not None else self.token_budget
                if tlimit is not None and d.total_tokens >= tlimit:
                    raise DecisionError("Token budget exhausted.")
                d.state = "Waiting for request interval" if attempt == 0 else "Waiting to retry"
                await self.gate.wait()
                d.requests += 1
                d.state = "Requesting"
                started = time.monotonic()
                record = dict(sequence=d.requests, agent=agent_id, provider=s.provider, model=s.model,
                              status="pending", latency=None, action=None, category=None,
                              input_tokens=None, output_tokens=None, total_tokens=None)
                record["cycle"] = observation.get("attempt", 1)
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
                    action = parse_crossing_action(reply.content, s.api_key,
                                                   wrapped=(s.response_format == "json_schema"))
                    # Unwrap handled in parse; if wrapped envelope, parse_crossing_action already unwraps.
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
                    raise DecisionError("Unexpected provider response.") from None
                else:
                    record.update(status="success", action=action.get("action"))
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
                    return action
                finally:
                    record["latency"] = time.monotonic() - started
        except asyncio.CancelledError:
            d.state = "Cancelled"
            raise

    # Sync wrapper for convenience.
    def decide_sync(self, observation):
        return asyncio.get_event_loop().run_until_complete(self.decide(observation))


# Factory functions.
def crossing_llm_controllers(settings, agents, provider=None, gate=None, identities=None):
    transport = provider if provider is not None else GroqProvider(settings)
    g = gate if gate is not None else RequestGate(settings.min_interval)
    idents = identities if identities is not None else DEFAULT_IDENTITIES
    return {a: CrossingLLMController(settings, transport, g, idents) for a in agents}


# Aliases.
LLMController = CrossingLLMController
CrossingController = CrossingLLMController
CrossingLLM = CrossingLLMController

groq_controllers = crossing_llm_controllers
groq_crossing_controllers = crossing_llm_controllers
llm_controllers = crossing_llm_controllers
create_llm_controllers = crossing_llm_controllers
create_controllers = crossing_llm_controllers
build_controllers = crossing_llm_controllers

# Back-compat message helpers expected by tests.
def messages_for_crossing(observation, settings=None, secret=""):
    if settings is None:
        settings = Settings()
    return build_messages(observation, settings, secret)

# Alias module-level functions already defined.

def messages_for(observation, settings=None, secret=""):
    from ..llm.settings import Settings
    if settings is None:
        settings = Settings()
    return build_messages(observation, settings, secret)

CROSSING_SYSTEM_PROMPT = build_system_prompt({}, Settings() if False else None) if False else None
try:
    from ..llm.settings import Settings as _S
    CROSSING_SYSTEM_PROMPT = build_system_prompt({}, _S())
except Exception:
    CROSSING_SYSTEM_PROMPT = ""
SYSTEM_PROMPT = CROSSING_SYSTEM_PROMPT
PROMPT = CROSSING_SYSTEM_PROMPT
