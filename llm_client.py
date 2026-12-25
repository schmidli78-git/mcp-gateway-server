"""Gemeinsamer LLM-Client fuer Chat und Analyse.

Stellt zwei Funktionen bereit:
- chat_completion: Einmaliger LLM-Aufruf (ohne Tool-Loop)
- run_tool_loop: Tool-Loop mit max_steps-Grenze

Beide nutzen httpx.AsyncClient und werden von webapp.py aufgerufen.
"""
from __future__ import annotations

import json
import time
import httpx
from typing import Any, Callable, Awaitable


async def chat_completion(
    profile: dict,
    messages: list[dict],
    *,
    tools: list[dict] | None = None,
    max_tokens: int = 4096,
    timeout: float = 120,
    sampling: dict | None = None,
    headers: dict | None = None,
    url: str | None = None,
    model: str | None = None,
    thinking: bool | None = None,
    response_format: dict | None = None,
) -> dict:
    """Einmaliger LLM-Aufruf (OpenAI-kompatibel).

    Returns:
        dict mit 'content' (str) und 'tool_calls' (list).
    Raises:
        httpx.HTTPStatusError bei HTTP-Fehler.
        httpx.TransportError bei Netzwerkfehler.
    """
    payload: dict[str, Any] = {
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if sampling:
        payload["temperature"] = sampling.get("temperature", 0.7)
        payload["top_p"] = sampling.get("top_p", 0.8)
    if tools:
        payload["tools"] = tools
    if model:
        payload["model"] = model
    if thinking is not None:
        payload["chat_template_kwargs"] = {"enable_thinking": bool(thinking)}
    if response_format:
        payload["response_format"] = response_format

    if url is None:
        url = profile.get("base_url", "") + "/v1/chat/completions"
    if headers is None:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if profile.get("api_key"):
            headers["Authorization"] = f"Bearer {profile['api_key']}"

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        return {"content": "", "tool_calls": []}

    msg = choices[0].get("message") or {}
    return {
        "content": msg.get("content") or "",
        "tool_calls": msg.get("tool_calls") or [],
    }


class ToolLoopTimeout(Exception):
    """Gesamtzeitlimit erreicht, bevor ein Text erzeugt wurde.

    Attribute: steps (berechete Schritte), total_timeout (Sekunden).
    """

    def __init__(self, steps: int, total_timeout: float):
        super().__init__(f"Zeitlimit von {int(total_timeout)} s erreicht nach {steps} Schritten.")
        self.steps = steps
        self.total_timeout = total_timeout


async def run_tool_loop(
    profile: dict,
    messages: list[dict],
    *,
    tools: list[dict] | None = None,
    max_tokens: int = 4096,
    timeout: float = 120,
    max_steps: int = 10,
    total_timeout: float | None = None,
    sampling: dict | None = None,
    headers: dict | None = None,
    url: str | None = None,
    model: str | None = None,
    thinking: bool | None = None,
    tool_runner: Callable[[str, dict], Awaitable[str] | str] | None = None,
) -> dict:
    """Tool-Loop: LLM-Aufruf mit automatischer Tool-Ausfuehrung.

    Fuehrt bis zu max_steps Runden aus. Wenn keine Tool-Calls mehr kommen,
    wird die letzte Antwort zurueckgegeben.

    Echtes Gesamtzeitlimit: total_timeout (Sekunden) begrenzt die gesamte
    Schleife. Vor jedem Schritt wird die Restzeit bis zum Deadline berechnet;
    ist sie <= 0, wird abgebrochen. Das Zeitlimit pro HTTP-Anfrage ist
    min(timeout, Rest). Bei Erreichen des Limits wird — wenn in einem
    frueheren Schritt Text erzeugt wurde — eine Teilantwort mit Hinweis
    zurueckgegeben (Ergebnis-Feld "truncated": "timeout"), sonst
    ToolLoopTimeout geworfen. Bei Erreichen von max_steps ebenso eine
    Teilantwort mit "truncated": "max_steps" (kein leerer Text).

    Args:
        profile: LLM-Profil dict (base_url, api_key, model, ...)
        messages: Startnachrichten (system + user)
        tools: Tool-Definitionen (OpenAI format)
        max_tokens: Max tokens pro Antwort
        timeout: Request-Timeout in Sekunden (pro HTTP-Anfrage, obere Schranke)
        max_steps: Maximale Tool-Loop-Runden
        total_timeout: Gesamtzeitlimit in Sekunden (None = kein Limit)
        sampling: Sampling-Parameter (temperature, top_p, ...)
        headers: Custom headers (wenn None, aus profile gebaut)
        url: Custom URL (wenn None, aus profile gebaut)
        model: Modell-Name (wenn None, aus profile)
        thinking: Thinking-Modus aktivieren
        tool_runner: Async/Sync callable(name, args) -> str.
                     Wenn None, werden Tool-Calls als Fehler zurueckgegeben.

    Returns:
        dict mit 'reply' (str), 'profile' (str), 'steps' (int) und
        optional 'truncated' ('timeout' oder 'max_steps').

    Raises:
        ToolLoopTimeout: Gesamtzeitlimit erreicht, bevor Text erzeugt wurde.
        httpx.HTTPStatusError / httpx.TransportError bei Netzwerkfehlern.
    """
    if url is None:
        url = profile.get("base_url", "") + "/v1/chat/completions"
    if headers is None:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if profile.get("api_key"):
            headers["Authorization"] = f"Bearer {profile['api_key']}"
    if model is None:
        model = profile.get("model")

    payload: dict[str, Any] = {
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if sampling:
        payload["temperature"] = sampling.get("temperature", 0.7)
        payload["top_p"] = sampling.get("top_p", 0.8)
    if tools:
        payload["tools"] = tools
    if model:
        payload["model"] = model
    if thinking is not None:
        payload["chat_template_kwargs"] = {"enable_thinking": bool(thinking)}

    content = ""
    deadline = time.monotonic() + total_timeout if total_timeout is not None else None
    async with httpx.AsyncClient(timeout=timeout) as client:
        for step in range(max_steps):
            # Echtes Gesamtzeitlimit: vor jedem Schritt die Restzeit pruefen
            # und das Zeitlimit pro HTTP-Anfrage auf min(timeout, Rest) setzen.
            req_timeout = timeout
            if deadline is not None:
                rest = deadline - time.monotonic()
                if rest <= 0:
                    if content:
                        return {
                            "reply": content + f" [Zeitlimit von {int(total_timeout)} s erreicht nach {step} Schritten]",
                            "profile": profile.get("name", ""),
                            "steps": step,
                            "truncated": "timeout",
                        }
                    raise ToolLoopTimeout(step, total_timeout)
                req_timeout = min(timeout, rest)

            resp = await client.post(url, json=payload, headers=headers, timeout=req_timeout)
            resp.raise_for_status()
            data = resp.json()

            choices = data.get("choices") or []
            if not choices:
                break

            msg = choices[0].get("message") or {}
            content = msg.get("content") or ""
            tool_calls = msg.get("tool_calls") or []

            # Keine Tool-Calls: Antwort fertig
            if not tool_calls:
                return {
                    "reply": content,
                    "profile": profile.get("name", ""),
                    "steps": step + 1,
                }

            # Tool-Calls ausfuehren
            messages.append(msg)
            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                try:
                    fn_args = json.loads(tc["function"]["arguments"] or "{}")
                except (json.JSONDecodeError, TypeError):
                    fn_args = {}

                if tool_runner is None:
                    result = f"Error: tool '{fn_name}' not found"
                else:
                    result = tool_runner(fn_name, fn_args)
                    if hasattr(result, "__await__"):
                        result = await result

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result,
                })

            # Naechste Runde
            payload["messages"] = messages

        # Max steps erreicht: Teilantwort mit Hinweis (kein leerer Text)
        return {
            "reply": content + f" [abgebrochen nach {max_steps} Schritten]",
            "profile": profile.get("name", ""),
            "steps": max_steps,
            "truncated": "max_steps",
        }
