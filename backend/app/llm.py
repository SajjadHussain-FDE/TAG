"""The one outbound LLM call (OpenRouter), answering in a strict JSON schema. Used for JDs and resumes."""
import asyncio
import json
from typing import TypeVar

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError

from .config import settings


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # strict JSON schema: every field required, nothing extra


T = TypeVar("T", bound=Strict)


async def _post(payload: dict) -> httpx.Response:
    """The network call itself (tests replace this)."""
    async with httpx.AsyncClient(timeout=120) as c:
        return await c.post(f"{settings.openrouter_base_url}/chat/completions", json=payload,
                            headers={"Authorization": f"Bearer {settings.openrouter_api_key}"})


async def ask(answer: type[T], system: str, document: str, *, timeout: float = 20, busy_waits: tuple = (), fallback: str = "") -> T:
    """`busy_waits`: seconds to sleep before each retry of a 429 or a network error (background jobs can wait; a person cannot).
    `fallback` is appended to the errors a person can work around by hand."""
    if not settings.openrouter_api_key:
        raise HTTPException(503, f"AI extraction is not set up (OPENROUTER_API_KEY). {fallback}".strip())
    payload = {
        "model": settings.llm_model, "temperature": 0, "reasoning": {"effort": "medium"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": f"<document>\n{document}\n</document>"}],
        "response_format": {"type": "json_schema", "json_schema": {"name": answer.__name__, "strict": True, "schema": answer.model_json_schema()}},
        # require_parameters: only providers that honour the schema. sort: the fastest of those.
        "provider": {"require_parameters": True, "sort": "throughput"},
    }
    waits, attempt, refusals = list(busy_waits), 0, 0
    while attempt < 2:
        try:
            r = await asyncio.wait_for(_post(payload), timeout)  # a hard limit for the whole call
        except (TimeoutError, httpx.TimeoutException):
            attempt += 1
            if attempt == 2:
                raise HTTPException(504, "The AI took too long. Try again.")
            continue
        except httpx.HTTPError:
            if waits:
                await asyncio.sleep(waits.pop(0))
                continue
            raise HTTPException(502, "Could not reach the AI provider. Try again.")
        if r.status_code in (401, 403):
            raise HTTPException(502, "The AI provider rejected the API key. Check OPENROUTER_API_KEY.")
        if r.status_code == 402:
            raise HTTPException(502, "The AI provider account is out of credit.")
        if r.status_code == 429:
            if waits:
                await asyncio.sleep(waits.pop(0))
                continue
            raise HTTPException(429, "The AI provider is busy. Try again in a minute.")
        if r.status_code == 400 and refusals < 2:  # the model now and then breaks the schema, sometimes twice running
            refusals += 1
            continue
        if r.status_code >= 500:
            attempt += 1
            continue
        if r.status_code != 200:
            raise HTTPException(502, f"The AI provider refused the request ({r.status_code}). Check LLM_MODEL.")
        try:
            return answer.model_validate(json.loads(r.json()["choices"][0]["message"]["content"]))
        except (ValueError, KeyError, IndexError, TypeError, ValidationError):
            attempt += 1
    raise HTTPException(502, f"The AI returned an unusable answer. Try again. {fallback}".strip())
