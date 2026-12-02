"""Provider adapters and error classification. Only this module talks to model APIs."""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from app.ai.context import estimate_tokens
from app.ai.registry import KEYS, ModelSpec
from app.core.config import get_settings

URLS = {  # all four speak the OpenAI chat-completions protocol
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "sarvam": "https://api.sarvam.ai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "huggingface": "https://router.huggingface.co/v1/chat/completions",
}
RETRYABLE = {"timeout", "rate_limit", "unavailable", "network"}
PROVIDER_WIDE = {"auth", "quota"}  # no other model of the same provider can succeed either


class ProviderError(Exception):
    def __init__(self, kind: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.kind, self.retry_after = kind, retry_after

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


def _kind(code: int) -> str:
    return ("auth" if code in (401, 403) else "quota" if code == 402 else "rate_limit" if code == 429 else "timeout" if code in (408, 504)
            else "unavailable" if code >= 500 else "bad_request")


def _classify(r: httpx.Response) -> ProviderError:
    code = r.status_code
    try:
        retry_after = float(r.headers.get("retry-after", ""))
    except ValueError:
        retry_after = None
    return ProviderError(_kind(code), f"HTTP {code} from provider", retry_after)  # bodies are not echoed: they may repeat request content


def _post(url: str, timeout: float, **kw) -> tuple[dict, int]:
    t = time.perf_counter()
    try:
        r = httpx.post(url, timeout=timeout, **kw)
    except httpx.TimeoutException as e:
        raise ProviderError("timeout", f"No response within {timeout:.0f} s") from e
    except httpx.HTTPError as e:
        raise ProviderError("network", f"Network error ({type(e).__name__})") from e
    if r.status_code != 200:
        raise _classify(r)
    try:
        return r.json(), int((time.perf_counter() - t) * 1000)
    except ValueError as e:
        raise ProviderError("unavailable", "Provider returned a non-JSON response") from e


def complete(spec: ModelSpec, messages: list[dict], params: dict, schema: dict | None = None) -> Completion:
    st = get_settings()
    prompt_estimate = sum(estimate_tokens(m["content"]) for m in messages)
    if spec.provider in URLS:
        attr, env = KEYS[spec.provider]
        key = getattr(st, attr).strip()
        if not key:
            raise ProviderError("auth", f"{env} is not configured")
        body = {"model": spec.model, "messages": messages, "temperature": params["temperature"], "top_p": params["top_p"], "max_tokens": params["max_tokens"]}
        if spec.provider == "groq" and "gpt-oss" in spec.model:
            body["reasoning_effort"] = "low"  # reasoning tokens count against max_tokens and the per-minute quota
        data, ms = _post(URLS[spec.provider], st.llm_timeout_seconds, headers={"Authorization": f"Bearer {key}", "api-subscription-key": key}, json=body)
        if isinstance(data.get("error"), dict) and not data.get("choices"):  # some routers report upstream errors inside a 200 reply
            code = data["error"].get("code")
            raise ProviderError(_kind(code) if isinstance(code, int) else "unavailable", f"Provider error {code}")
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise ProviderError("unavailable", "Unexpected response shape from provider") from e
        u = data.get("usage") or {}
        return Completion(text, u.get("prompt_tokens") or prompt_estimate, u.get("completion_tokens") or estimate_tokens(text), ms)
    if spec.provider == "ollama":
        body = {"model": spec.model, "messages": messages, "stream": False, "think": False,
                "options": {"temperature": params["temperature"], "top_p": params["top_p"], "num_predict": params["max_tokens"], "num_ctx": spec.context_tokens}}
        if schema:
            body["format"] = schema
        data, ms = _post(f"{st.ollama_url}/api/chat", st.ollama_timeout_seconds, json=body)
        text = (data.get("message") or {}).get("content") or ""
        return Completion(text, data.get("prompt_eval_count") or prompt_estimate, data.get("eval_count") or estimate_tokens(text), ms)
    raise ProviderError("bad_request", f"Unknown provider '{spec.provider}'")
