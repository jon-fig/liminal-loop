"""The Groq OpenAI-compatible Chat Completions transport."""
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Protocol

import httpx

from .actions import STRICT_FORMAT

from ..simulation.controller import DecisionError


class ProviderError(DecisionError):
    def __init__(self, message, *, retryable=False, retry_after=0.0, category="provider", limits=None):
        super().__init__(message)
        self.category = category
        self.limits = limits or {}
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class Reply:
    content: str | None
    usage: dict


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
            if status == 404 or code in ("model_not_found", "model_decommissioned", "model_permission_blocked"):
                raise ProviderError(f"Groq model {s.model} is unavailable for this account (HTTP {status}).")
            quota = status == 402 or code in ("insufficient_quota", "quota_exceeded", "billing_hard_limit_reached")
            if status in (401, 403) and not quota:
                raise ProviderError(f"Groq denied access to {s.model} (HTTP {status}). Check the API key and model access.")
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
            raise ProviderError(f"Groq {reason} for {s.model} (HTTP {status}).", retryable=retry and not quota,
                                category=category, limits=limits,
                                retry_after=retry_seconds(response.headers.get("retry-after")))
        if not isinstance(data, dict):
            raise ProviderError("Groq returned an invalid response envelope.", retryable=True)
        usage = data.get("usage")
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"] if choice.get("finish_reason") == "stop" else None
        except (KeyError, IndexError, TypeError, AttributeError):
            content = None
        # Raw bodies, reasoning and HTTP headers never enter diagnostics or agent history.
        return Reply(content, usage if isinstance(usage, dict) else {})
