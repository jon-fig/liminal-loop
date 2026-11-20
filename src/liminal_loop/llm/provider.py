"""The Groq OpenAI-compatible Chat Completions transport."""
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Protocol

import httpx

from .actions import STRICT_FORMAT

from ..simulation.controller import DecisionError


class ProviderError(DecisionError):
    def __init__(self, message, *, retryable=False, retry_after=0.0, category="provider", limits=None, details=None, usage=None):
        super().__init__(message)
        self.details = details or {}
        self.usage = usage or {}
        self.category = category
        self.limits = limits or {}
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class Reply:
    content: str | None
    usage: dict
    finish_reason: str = "stop"


class Provider(Protocol):
    async def complete(self, messages: list[dict]) -> Reply: ...


def retry_seconds(value):
    if not value:
        return 0.0
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return 0.0
    return max(0.0, seconds) if math.isfinite(seconds) else 0.0


def generation_note(value):
    if not isinstance(value, str) or not value or len(value) > 32768:
        return "Generation cause undetermined."
    try:
        json.loads(value)
    except json.JSONDecodeError as exc:
        if exc.msg.startswith("Unterminated string"):
            return "JSON appears to end inside a string."
        if exc.msg == "Extra data":
            return "JSON contains trailing data."
        if exc.pos >= len(value.rstrip()):
            return "JSON appears incomplete."
    except (ValueError, RecursionError):
        pass
    else:
        return "Generation parses as JSON but failed provider validation."
    return "Generation cause undetermined."


def safe_identifier(value, secret):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value):
        if not value.lower().startswith("gsk_") and not (secret and secret in value):
            return value


class GroqProvider:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport

    async def complete(self, messages):
        s = self.settings
        payload = dict(model=s.model, temperature=s.temperature, max_completion_tokens=s.max_output_tokens,
                       response_format={"type": "json_object"}, tool_choice="none", messages=messages)
        if s.response_format == "json_schema":
            payload["response_format"] = STRICT_FORMAT
        if s.reasoning_effort != "default":
            payload["reasoning_effort"] = s.reasoning_effort
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=s.timeout) as client:
                response = await client.post(s.base_url + "/chat/completions", json=payload,
                                             headers={"Authorization": "Bearer " + s.api_key})
        except httpx.TimeoutException:
            raise ProviderError("Groq request timed out.", retryable=True, category="timeout") from None
        except httpx.RequestError:
            raise ProviderError("Could not connect to Groq.", retryable=True, category="connection") from None

        status = response.status_code
        try:
            data = response.json()
        except (ValueError, RecursionError):
            data = {}
        if status != 200:
            error = data.get("error") if isinstance(data, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            quota = status == 402 or code in ("insufficient_quota", "quota_exceeded", "billing_hard_limit_reached")
            retry = status in (408, 429) or 500 <= status < 600
            limits = {}
            for metric in ("requests", "tokens"):
                for measure in ("limit", "remaining"):
                    name = f"x-ratelimit-{measure}-{metric}"
                    value = response.headers.get(name, "")
                    if value.isascii() and value.isdecimal() and len(value) <= 16:
                        limits[name] = int(value)
            category = "quota" if quota else "rate_limit" if status == 429 else f"http_{status}"
            reason = category.replace("_", " ") if quota or status == 429 else "request error"
            details = dict(http_status=status, code=safe_identifier(code, s.api_key),
                           error_type=safe_identifier(error.get("type"), s.api_key) if isinstance(error, dict) else None,
                           request_id=safe_identifier(response.headers.get("x-request-id") or
                               (data.get("request_id") if isinstance(data, dict) else None), s.api_key))
            if code == "json_validate_failed":
                category = code
                reason = generation_note(error.get("failed_generation"))
            elif status == 404 or code in ("model_not_found", "model_decommissioned", "model_permission_blocked"):
                reason = "model unavailable"
            elif status in (401, 403):
                reason = "denied access"
            raise ProviderError(f"Groq {reason} for {s.model} (HTTP {status}).", retryable=retry and not quota,
                                category=category, limits=limits, details=details,
                                usage=data.get("usage") if isinstance(data, dict) and isinstance(data.get("usage"), dict) else {},
                                retry_after=retry_seconds(response.headers.get("retry-after")))
        if not isinstance(data, dict):
            raise ProviderError("Groq returned an invalid response envelope.", retryable=True)
        usage = data.get("usage")
        finish = "unknown"
        try:
            choice = data["choices"][0]
            finish = safe_identifier(choice.get("finish_reason"), s.api_key) or "unknown"
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError, AttributeError):
            content = None
        # Raw bodies, reasoning and HTTP headers never enter diagnostics or agent history.
        return Reply(content, usage if isinstance(usage, dict) else {}, finish)
