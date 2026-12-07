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
    def __init__(self, message, *, retryable=False, retry_after=0.0, category="provider", limits=None,
                 details=None, usage=None, session_fatal=False):
        super().__init__(message)
        self.details = details or {}
        self.usage = usage or {}
        self.category = category
        self.limits = limits or {}
        self.retryable = retryable
        self.retry_after = retry_after
        self.session_fatal = session_fatal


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


LIMIT_WINDOW = re.compile(r"on (tokens|requests) per (day|minute)", re.IGNORECASE)
LIMIT_USAGE = re.compile(r"Limit\s+(\d+),\s+Used\s+(\d+)", re.IGNORECASE)
GENERATION_FAILURES = ("json_validate_failed", "output_parse_failed")


def rate_limit_window(message):
    """The window a provider names in its error body, or None when it does not say."""
    if not isinstance(message, str) or len(message) > 4096:
        return None
    found = LIMIT_WINDOW.search(message)
    return found.group(2).lower() if found else None


def rate_limit_usage(message):
    if not isinstance(message, str) or len(message) > 4096:
        return None, None
    found = LIMIT_USAGE.search(message)
    return (int(found.group(1)), int(found.group(2))) if found else (None, None)


def sanitized_error(message, secret):
    """Keep a short provider explanation while removing credential-shaped text."""
    if not isinstance(message, str):
        return None
    message = message[:512]
    if secret:
        message = message.replace(secret, "[redacted]")
    return re.sub(r"(?i)authorization\s*:[^\r\n]*|bearer\s+\S+|gsk_[\w-]+", "[redacted]", message)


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
        name = {"nvidia": "NVIDIA NIM", "gemini": "Gemini"}.get(s.provider, "Groq")
        if s.provider == "gemini":
            # Gemini's REST API uses generateContent, role/parts content, and a
            # dedicated API-key header rather than OpenAI chat completions.
            contents = []
            system_instruction = None
            for message in messages:
                role = message.get("role")
                content = message.get("content", "")
                if role == "system":
                    system_instruction = {"parts": [{"text": content}]}
                elif role in ("user", "assistant"):
                    gemini_role = "model" if role == "assistant" else "user"
                    contents.append({"role": gemini_role, "parts": [{"text": content}]})
            payload = {"contents": contents,
                       "generationConfig": {"temperature": s.temperature,
                                            "maxOutputTokens": s.max_output_tokens,
                                            "responseMimeType": "application/json"}}
            if system_instruction:
                payload["systemInstruction"] = system_instruction
            endpoint = f"{s.base_url}/models/{s.model}:generateContent"
            headers = {"x-goog-api-key": s.api_key}
        elif s.provider == "nvidia":
            # NIM documents the OpenAI chat shape but not Groq's reasoning controls
            # or strict-schema subset. Local validation and one repair retry hold
            # the action contract instead of assuming those parameters exist.
            payload = dict(model=s.model, temperature=s.temperature, max_tokens=s.max_output_tokens,
                           messages=messages)
            endpoint = s.base_url + "/chat/completions"
            headers = {"Authorization": "Bearer " + s.api_key}
        else:
            payload = dict(model=s.model, temperature=s.temperature, max_completion_tokens=s.max_output_tokens,
                           response_format={"type": "json_object"}, tool_choice="none", messages=messages)
            if s.response_format == "json_schema":
                payload["response_format"] = STRICT_FORMAT
            if s.reasoning_effort != "default":
                payload["reasoning_effort"] = s.reasoning_effort
            endpoint = s.base_url + "/chat/completions"
            headers = {"Authorization": "Bearer " + s.api_key}
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=s.timeout) as client:
                response = await client.post(endpoint, json=payload, headers=headers)
        except httpx.TimeoutException:
            raise ProviderError(f"{name} request timed out.", retryable=True, category="timeout") from None
        except httpx.RequestError:
            raise ProviderError(f"Could not connect to {name}.", retryable=True, category="connection") from None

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
                    header = f"x-ratelimit-{measure}-{metric}"
                    value = response.headers.get(header, "")
                    if value.isascii() and value.isdecimal() and len(value) <= 16:
                        limits[header] = int(value)
            message = error.get("message") if isinstance(error, dict) else None
            window = rate_limit_window(message)
            limit, used = rate_limit_usage(message) if window else (None, None)
            if window:
                limits["window"] = window
                limits["limit"] = limit
                limits["used"] = used
            tool_failure = code == "tool_use_failed" or (isinstance(message, str) and "tool_use_failed" in message)
            category = ("quota" if quota else "rate_limit" if status == 429 else
                        "invalid_tool_call" if tool_failure else f"http_{status}")
            reason = category.replace("_", " ") if quota or status == 429 else "request error"
            details = dict(http_status=status, code=safe_identifier(code, s.api_key),
                           error_type=safe_identifier(error.get("type"), s.api_key) if isinstance(error, dict) else None,
                           provider_message=sanitized_error(message, s.api_key),
                           request_id=safe_identifier(response.headers.get("x-request-id") or
                               (data.get("request_id") if isinstance(data, dict) else None), s.api_key))
            if code in GENERATION_FAILURES:
                category = code
                reason = generation_note(error.get("failed_generation"))
                retry = True
            elif status == 404 or code in ("model_not_found", "model_decommissioned", "model_permission_blocked"):
                reason = "model unavailable"
            elif status in (401, 403):
                reason = "denied access"
            fatal = window == "day"
            text = f"{name} {reason} for {s.model} (HTTP {status})."
            if fatal:
                category = "quota_exhausted"
                used_text = f" {used}/{limit}" if used is not None and limit else ""
                text = (f"{name} daily quota exhausted for {s.model}{used_text}. "
                        "Not retrying; the provider must reset the window.")
            raise ProviderError(text, retryable=retry and not quota and not fatal,
                                category=category, limits=limits, details=details,
                                usage=data.get("usage") if isinstance(data, dict) and isinstance(data.get("usage"), dict) else {},
                                retry_after=retry_seconds(response.headers.get("retry-after")),
                                session_fatal=fatal)
        if not isinstance(data, dict):
            raise ProviderError(f"{name} returned an invalid response envelope.", retryable=True)
        if s.provider == "gemini":
            usage_meta = data.get("usageMetadata") if isinstance(data, dict) else None
            usage_meta = usage_meta if isinstance(usage_meta, dict) else {}
            usage = {"prompt_tokens": usage_meta.get("promptTokenCount"),
                     "completion_tokens": usage_meta.get("candidatesTokenCount"),
                     "total_tokens": usage_meta.get("totalTokenCount")}
            finish = "unknown"
            content = None
            try:
                candidate = data["candidates"][0]
                finish = candidate.get("finishReason", "unknown")
                parts = candidate["content"]["parts"]
                content = "".join(part["text"] for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str))
            except (KeyError, IndexError, TypeError, AttributeError):
                pass
            if finish == "STOP":
                finish = "stop"
            elif finish == "MAX_TOKENS":
                finish = "length"
            elif finish not in (None, "unknown"):
                finish = str(finish).lower()
            return Reply(content, usage, finish)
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
