from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.config import AppSettings


@dataclass
class LLMResponse:
    text: str = ""
    parsed_json: Optional[dict[str, Any]] = None
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    provider_used: str = "local_rule"
    is_fallback: bool = False
    error: str = ""


def _extract_json_block(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    cleaned = text.strip()
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else {"result": data}
    except Exception:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(cleaned[start : end + 1])
                return data if isinstance(data, dict) else {"result": data}
            except Exception:
                return None
    return None


class LLMGateway:
    """Provider-agnostic LLM client supporting Gemini, OpenAI, Anthropic, and Ollama."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    def update_settings(self, settings: AppSettings) -> None:
        self.settings = settings

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = True,
        temperature: float = 0.1,
    ) -> LLMResponse:
        t0 = time.perf_counter()
        if not self.settings.has_live_llm():
            return LLMResponse(
                provider_used="local_rule",
                is_fallback=True,
                latency_ms=int((time.perf_counter() - t0) * 1000),
            )

        provider = self.settings.provider
        try:
            if provider == "gemini":
                resp = self._call_gemini(system_prompt, user_prompt, expect_json, temperature)
            elif provider == "openai":
                resp = self._call_openai(system_prompt, user_prompt, expect_json, temperature)
            elif provider == "anthropic":
                resp = self._call_anthropic(system_prompt, user_prompt, expect_json, temperature)
            elif provider == "ollama":
                resp = self._call_ollama(system_prompt, user_prompt, expect_json, temperature)
            else:
                return LLMResponse(provider_used="local_rule", is_fallback=True)

            resp.latency_ms = int((time.perf_counter() - t0) * 1000)
            if expect_json and resp.parsed_json is None:
                resp.parsed_json = _extract_json_block(resp.text)
            return resp
        except Exception as exc:
            return LLMResponse(
                provider_used=f"{provider}_fallback",
                is_fallback=True,
                error=str(exc),
                latency_ms=int((time.perf_counter() - t0) * 1000),
            )

    def _call_gemini(
        self, system_prompt: str, user_prompt: str, expect_json: bool, temperature: float
    ) -> LLMResponse:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.settings.gemini_api_key.strip())
        cfg_kwargs: dict[str, Any] = {
            "system_instruction": system_prompt,
            "temperature": temperature,
        }
        if expect_json:
            cfg_kwargs["response_mime_type"] = "application/json"

        response = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        text = getattr(response, "text", "") or ""
        usage = getattr(response, "usage_metadata", None)
        tok_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tok_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        return LLMResponse(
            text=text,
            parsed_json=_extract_json_block(text) if expect_json else None,
            tokens_in=tok_in,
            tokens_out=tok_out,
            provider_used=f"gemini:{self.settings.gemini_model}",
            is_fallback=False,
        )

    def _call_openai(
        self, system_prompt: str, user_prompt: str, expect_json: bool, temperature: float
    ) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key.strip()}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.settings.openai_model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if expect_json:
            payload["response_format"] = {"type": "json_object"}

        with httpx.Client(timeout=45.0) as client:
            r = client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()

        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        return LLMResponse(
            text=text,
            parsed_json=_extract_json_block(text) if expect_json else None,
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
            provider_used=f"openai:{self.settings.openai_model}",
        )

    def _call_anthropic(
        self, system_prompt: str, user_prompt: str, expect_json: bool, temperature: float
    ) -> LLMResponse:
        headers = {
            "x-api-key": self.settings.anthropic_api_key.strip(),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.settings.anthropic_model,
            "max_tokens": 2048,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=45.0) as client:
            r = client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()

        text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
        usage = data.get("usage", {})
        return LLMResponse(
            text=text,
            parsed_json=_extract_json_block(text) if expect_json else None,
            tokens_in=int(usage.get("input_tokens", 0)),
            tokens_out=int(usage.get("output_tokens", 0)),
            provider_used=f"anthropic:{self.settings.anthropic_model}",
        )

    def _call_ollama(
        self, system_prompt: str, user_prompt: str, expect_json: bool, temperature: float
    ) -> LLMResponse:
        url = f"{self.settings.ollama_base_url.rstrip('/')}/api/chat"
        payload: dict[str, Any] = {
            "model": self.settings.ollama_model,
            "stream": False,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if expect_json:
            payload["format"] = "json"
        with httpx.Client(timeout=60.0) as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            data = r.json()

        text = data.get("message", {}).get("content", "")
        return LLMResponse(
            text=text,
            parsed_json=_extract_json_block(text) if expect_json else None,
            tokens_in=int(data.get("prompt_eval_count", 0)),
            tokens_out=int(data.get("eval_count", 0)),
            provider_used=f"ollama:{self.settings.ollama_model}",
        )
