"""Load a local dotenv file without modifying the process environment."""
import math
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dotenv import dotenv_values


from ..simulation.roster import participants


PROVIDERS = {
    "groq": dict(key="GROQ_API_KEY", base="https://api.groq.com/openai/v1", model="openai/gpt-oss-120b"),
    "nvidia": dict(key="NVIDIA_API_KEY", base="https://integrate.api.nvidia.com/v1",
                   model="meta/llama-3.3-70b-instruct"),
    "gemini": dict(key="GEMINI_API_KEY", base="https://generativelanguage.googleapis.com/v1beta", model="gemini-3.8-flash"),
}


@dataclass(frozen=True)
class Settings:
    mode: str = "deterministic"
    provider: str = "groq"
    api_key: str = field(default="", repr=False)
    model: str = "openai/gpt-oss-120b"
    base_url: str = "https://api.groq.com/openai/v1"
    temperature: float = 0.7
    max_output_tokens: int = 1024
    timeout: float = 60
    min_interval: float = 2
    max_retries: int = 2

    response_format: str = "json_object"
    reasoning_effort: str = "default"
    trace_path: str = ""

    active_agents: tuple[str, ...] = ("jay", "mark", "stan")

    @classmethod
    def load(cls, path=".env", environ=None):
        env = {**dotenv_values(path, interpolate=False), **(os.environ if environ is None else environ)}
        raw = env.get("ACTIVE_AGENTS", ",".join(cls.active_agents)) or ""
        active = participants((name.strip() for name in raw.split(",")), cls.active_agents)
        mode = env.get("CONTROLLER_MODE", cls.mode)
        if mode == "deterministic":
            return cls(active_agents=active)
        if mode != "llm":
            raise ValueError("CONTROLLER_MODE must be deterministic or llm.")
        provider = (env.get("LLM_PROVIDER", cls.provider) or "").strip().lower()
        if provider not in PROVIDERS:
            raise ValueError("LLM_PROVIDER must be groq, nvidia or gemini.")
        spec = PROVIDERS[provider]
        key = (env.get(spec["key"]) or "").strip()
        if not key:
            raise ValueError(f"LLM mode requires {spec['key']}.")
        model = (env.get("LLM_MODEL", spec["model"]) or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", model) or key in model:
            raise ValueError("LLM_MODEL must contain a model identifier.")
        base = (env.get("LLM_BASE_URL", spec["base"]) or "").rstrip("/")
        try:
            url = urlsplit(base)
            valid_url = url.scheme == "https" and url.hostname and not (url.username or url.password or url.query or url.fragment)
        except ValueError:
            valid_url = False
        if not valid_url or key in base:
            raise ValueError("LLM_BASE_URL must be an HTTPS API base without credentials, query or fragment.")

        def number(name, cast, default, minimum, maximum=None):
            try:
                value = cast(env.get(name, default))
                if not math.isfinite(value) or value < minimum or (maximum is not None and value > maximum):
                    raise ValueError
            except (ValueError, TypeError, OverflowError):
                raise ValueError(f"Invalid value for {name}.") from None
            return value

        supported = (provider == "groq" and base == PROVIDERS["groq"]["base"]
                     and model in {"openai/gpt-oss-120b", "openai/gpt-oss-20b"})
        effort = env.get("LLM_REASONING_EFFORT", "low" if supported else "default")
        if effort not in ("default", "low", "medium", "high") or (not supported and effort != "default"):
            raise ValueError("LLM_REASONING_EFFORT requires default, or low/medium/high on Groq GPT-OSS.")
        fmt = env.get("LLM_RESPONSE_FORMAT", "json_schema" if supported else "json_object")
        if fmt not in ("json_object", "json_schema") or (fmt == "json_schema" and not supported):
            raise ValueError("LLM_RESPONSE_FORMAT requires json_object, or json_schema on Groq GPT-OSS.")
        trace = (env.get("LLM_TRACE_PATH") or "").strip()
        if len(trace) > 512 or "\x00" in trace:
            raise ValueError("Invalid value for LLM_TRACE_PATH.")
        return cls(active_agents=active, response_format=fmt, reasoning_effort=effort, mode=mode, api_key=key, model=model, base_url=base,
                   provider=provider, trace_path=trace,
                   temperature=number("LLM_TEMPERATURE", float, cls.temperature, 0, 2),
                   max_output_tokens=number("LLM_MAX_OUTPUT_TOKENS", int, cls.max_output_tokens, 1),
                   timeout=number("LLM_REQUEST_TIMEOUT", float, cls.timeout, .001),
                   min_interval=number("LLM_MIN_REQUEST_INTERVAL", float, cls.min_interval, 0),
                   max_retries=number("LLM_MAX_RETRIES", int, cls.max_retries, 0, 10))
