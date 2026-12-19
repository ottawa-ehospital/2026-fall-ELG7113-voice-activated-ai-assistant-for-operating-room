"""Local LLM client (Ollama). The model's whole job: read a transcript, say which tool to run.

Two ways to ask, because small local models vary:
  * "tools": Ollama's native tool calling (best when the model supports it).
  * "json":  schema-constrained JSON output (`format`), which works with ANY model because the
             decoder is forced to emit valid JSON naming one of our tools.
LLM_STRATEGY=auto tries tools first and switches to json if the model reports no tool support.

Raises LLMError (not HTTPException): the assistant treats any failure as "fall back", so the
HTTP layer never needs to know the model hiccuped.
"""
import json
import logging
import re
from typing import Any, Optional

import httpx

import config

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """The LLM was unreachable, errored, or returned something unusable."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


_tools_unsupported = False  # remembered after the first "does not support tools" reply


# --- parsing (pure functions, unit-tested) ------------------------------------------------


def _as_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def extract_tool_call(data: dict) -> Optional[tuple[str, dict]]:
    """Pull (tool_name, arguments) from an Ollama /api/chat response, or None if the model chose no tool.

    Handles two shapes: structured `tool_calls`, and models that print the call as JSON text.
    """
    message = data.get("message") or {}
    calls = message.get("tool_calls") or []
    if calls:
        fn = calls[0].get("function") or {}
        return fn.get("name", ""), _as_dict(fn.get("arguments"))

    content = (message.get("content") or "").strip()
    match = re.search(r"\{[\s\S]*\}", content)
    if match:
        try:
            obj = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        if isinstance(obj, dict) and isinstance(obj.get("name"), str):
            return obj["name"], _as_dict(obj.get("arguments") or obj.get("parameters"))
    return None


def extract_json_choice(data: dict) -> Optional[tuple[str, dict]]:
    """Parse the json strategy's reply: {"tool": "get_vitals", "args": {...}} or {"tool": "none"}."""
    content = ((data.get("message") or {}).get("content") or "").strip()
    try:
        obj = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Model did not return valid JSON: {content[:120]!r}") from exc
    if not isinstance(obj, dict):
        raise LLMError(f"Unexpected JSON shape: {content[:120]!r}")
    tool = str(obj.get("tool", "none")).strip()
    if tool.lower() in ("", "none", "null"):
        return None
    return tool, _as_dict(obj.get("args") or obj.get("arguments"))


def _catalog(tools: list[dict]) -> str:
    """Plain-text tool list for the json strategy (which has no native tool definitions)."""
    lines = []
    for t in tools:
        fn = t["function"]
        params = []
        for name, spec in fn["parameters"].get("properties", {}).items():
            kind = "|".join(map(str, spec["enum"])) if "enum" in spec else spec.get("type", "any")
            params.append(f"{name} ({kind})")
        lines.append(f"- {fn['name']}: {fn['description']} Arguments: {', '.join(params) or 'none'}")
    return "\n".join(lines)


def _routing_schema(tools: list[dict]) -> dict:
    names = [t["function"]["name"] for t in tools] + ["none"]
    return {
        "type": "object",
        "properties": {"tool": {"type": "string", "enum": names}, "args": {"type": "object"}},
        "required": ["tool", "args"],
    }


# --- HTTP ---------------------------------------------------------------------------------


async def _post_chat(payload: dict) -> dict:
    try:
        async with httpx.AsyncClient(timeout=config.LLM_TIMEOUT_S + 2) as client:
            r = await client.post(f"{config.LLM_URL}/api/chat", json=payload)
            r.raise_for_status()
            return r.json()
    except httpx.HTTPStatusError as exc:
        raise LLMError(f"LLM HTTP {exc.response.status_code}: {exc.response.text[:200]}",
                       status=exc.response.status_code) from exc
    except httpx.RequestError as exc:
        raise LLMError(f"LLM connection error: {exc}") from exc
    except ValueError as exc:
        raise LLMError("LLM returned a non-JSON response") from exc


def _payload(system: str, user: str, **extra: Any) -> dict:
    return {
        "model": config.LLM_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "keep_alive": "30m",
        **extra,
    }


async def _choose_with_tools(system: str, user: str, tools: list[dict]) -> Optional[tuple[str, dict]]:
    data = await _post_chat(_payload(system, user, tools=tools, options={"temperature": 0, "num_predict": 128}))
    return extract_tool_call(data)


async def _choose_with_json(system: str, user: str, tools: list[dict]) -> Optional[tuple[str, dict]]:
    system = (
        f"{system}\n\nAvailable tools:\n{_catalog(tools)}\n\n"
        'Reply with ONLY JSON: {"tool": "<tool name or none>", "args": {...}}.'
    )
    data = await _post_chat(
        _payload(system, user, format=_routing_schema(tools), options={"temperature": 0, "num_predict": 160})
    )
    return extract_json_choice(data)


async def choose_tool(system: str, user: str, tools: list[dict]) -> Optional[tuple[str, dict]]:
    """Ask the model which tool to run. Returns None when it declines to pick one."""
    global _tools_unsupported
    strategy = config.LLM_STRATEGY
    if strategy == "json" or (strategy == "auto" and _tools_unsupported):
        return await _choose_with_json(system, user, tools)
    try:
        return await _choose_with_tools(system, user, tools)
    except LLMError as exc:
        if strategy == "auto" and exc.status == 400 and "tool" in str(exc).lower():
            _tools_unsupported = True
            logger.warning("%s has no native tool support; switching to JSON mode", config.LLM_MODEL)
            return await _choose_with_json(system, user, tools)
        raise


async def complete(system: str, user: str, max_tokens: int = 80) -> str:
    """Plain text completion (used for translation). Raises LLMError like the other calls."""
    data = await _post_chat(_payload(system, user, options={"temperature": 0, "num_predict": max_tokens}))
    return ((data.get("message") or {}).get("content") or "").strip()


async def list_models() -> list[str]:
    async with httpx.AsyncClient(timeout=3.0) as client:
        r = await client.get(f"{config.LLM_URL}/api/tags")
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]


async def warm_up() -> None:
    """Load the model into memory so the first real command isn't slow. Never raises."""
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            await client.post(
                f"{config.LLM_URL}/api/chat",
                json={"model": config.LLM_MODEL, "messages": [{"role": "user", "content": "ok"}],
                      "stream": False, "keep_alive": "30m", "options": {"num_predict": 1}},
            )
    except Exception:  # noqa: BLE001 - warm-up is best effort
        pass
