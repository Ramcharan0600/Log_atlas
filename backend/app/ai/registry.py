"""Model catalogue. Keys are what the UI sends back; provider credentials never leave the backend."""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from app.core.config import get_settings


@dataclass(frozen=True)
class ModelSpec:
    key: str
    provider: str          # groq | sarvam | openrouter | huggingface | ollama
    model: str             # provider-side model id
    label: str
    family: str            # used to prefer an independent verifier
    quality: int           # 1-5, relative judgement used by the selection rules
    speed: int             # 1-5
    context_tokens: int
    price_in: float        # USD per 1M input tokens (budget estimate)
    price_out: float
    open_weight: bool = True


# Groq prices are the ones its /models endpoint reported on 2026-11-30; OpenRouter ":free" models cost nothing but are rate limited.
# Hugging Face prices are conservative estimates from the upper-middle of the providers listed by the router
# (https://router.huggingface.co/v1/models, checked 2026-11-30). The real charge depends on which provider serves the call.
CATALOG: list[ModelSpec] = [
    ModelSpec("groq:gpt-oss-120b", "groq", "openai/gpt-oss-120b", "gpt-oss 120B", "gpt-oss", 5, 5, 128000, 0.15, 0.60),
    ModelSpec("groq:qwen3.8-27b", "groq", "qwen/qwen3.8-27b", "Qwen 3.8 27B", "qwen", 4, 5, 128000, 0.80, 4.00),
    ModelSpec("groq:gpt-oss-20b", "groq", "openai/gpt-oss-20b", "gpt-oss 20B", "gpt-oss", 3, 5, 128000, 0.075, 0.30),
    # Quality 1 keeps Auto from choosing it: sarvam-105b spends >6000 hidden reasoning tokens on a real analysis prompt and never reaches the JSON (tested 2026-12-02), so it is manual-only.
    # Sarvam bills in INR (about Rs 10 in / Rs 25 out per 1M tokens, docs.sarvam.ai/api/pricing); converted at roughly Rs 85/USD and rounded up. Context size is a conservative guess.
    ModelSpec("sarvam:sarvam-105b", "sarvam", "sarvam-105b", "Sarvam 105B", "sarvam", 1, 3, 32000, 0.12, 0.30),
    ModelSpec("openrouter:gemma-4-31b", "openrouter", "google/gemma-4-31b-it:free", "Gemma 4 31B (free)", "gemma", 4, 2, 128000, 0.0, 0.0),
    ModelSpec("openrouter:nemotron-3-ultra", "openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", "Nemotron 3 Ultra (free)", "nemotron", 4, 1, 128000, 0.0, 0.0),
    ModelSpec("hf:gpt-oss-120b", "huggingface", "openai/gpt-oss-120b", "gpt-oss 120B", "gpt-oss", 5, 3, 128000, 0.35, 0.75),
    ModelSpec("hf:llama-3.3-70b", "huggingface", "meta-llama/Llama-3.3-70B-Instruct", "Llama 3.3 70B", "llama", 4, 3, 128000, 0.72, 0.79),
    ModelSpec("hf:gpt-oss-20b", "huggingface", "openai/gpt-oss-20b", "gpt-oss 20B", "gpt-oss", 3, 4, 128000, 0.20, 0.30),
    ModelSpec("hf:llama-3.1-8b", "huggingface", "meta-llama/Llama-3.1-8B-Instruct", "Llama 3.1 8B", "llama", 2, 5, 128000, 0.22, 0.22),
]

KEYS = {"groq": ("groq_api_key", "GROQ_API_KEY"), "sarvam": ("sarvam_api_key", "SARVAM_API_KEY"), "openrouter": ("openrouter_api_key", "OPENROUTER_API_KEY"), "huggingface": ("hf_token", "HF_TOKEN")}
BLOCK_REASON = {"auth": "the provider rejected the credential", "quota": "the provider account has no credit left"}
_blocked: dict[str, tuple[float, str]] = {}  # provider name or model key -> (until, reason)
_ollama_cache: tuple[float, list[str]] = (0.0, [])


def block_provider(provider: str, kind: str) -> None:
    """Circuit breaker for failures that retrying cannot fix."""
    _blocked[provider] = (time.monotonic() + get_settings().provider_cooldown_seconds, BLOCK_REASON.get(kind, kind))


def block_model(key: str, kind: str) -> None:
    """A model that kept failing after its retries (rate limit, timeout, outage) is skipped for a short while."""
    _blocked[key] = (time.monotonic() + get_settings().model_cooldown_seconds, f"recently failed: {kind}")


def reset_blocks() -> None:
    _blocked.clear()


def _ollama_installed() -> list[str]:
    """Names of locally installed Ollama models (empty if the server is not reachable). Cached for 30 s."""
    global _ollama_cache
    st = get_settings()
    if not st.ollama_enabled:
        return []
    at, names = _ollama_cache
    if at and time.monotonic() - at < 30:
        return names
    try:
        r = httpx.get(f"{st.ollama_url}/api/tags", timeout=2.0)
        r.raise_for_status()
        names = [m["name"] for m in r.json().get("models", []) if "embed" not in m["name"]]
    except Exception:  # noqa: BLE001 - an unreachable local server simply means "no local models"
        names = []
    _ollama_cache = (time.monotonic(), names)
    return names


def all_models() -> list[ModelSpec]:
    st = get_settings()
    installed = [n for n in _ollama_installed() if not st.ollama_model or n == st.ollama_model]
    local = [ModelSpec(f"ollama:{n}", "ollama", n, f"{n} (local)", n.split(":")[0], 2, 1, st.ollama_context_tokens, 0.0, 0.0) for n in installed]
    extra = []
    for provider, name in (("groq", st.groq_model.strip()), ("openrouter", st.openrouter_model.strip())):
        if name and not any(m.provider == provider and m.model == name for m in CATALOG):
            free = name.endswith(":free")  # unknown paid models get a deliberately high price estimate
            extra.append(ModelSpec(f"{provider}:{name}", provider, name, name, name.split("/")[0], 3, 3, 32000, 0.0 if free else 1.0, 0.0 if free else 4.0))
    return CATALOG + extra + local


def availability(spec: ModelSpec) -> tuple[bool, str]:
    st = get_settings()
    until, reason = _blocked.get(spec.key, (0.0, ""))
    if time.monotonic() < until:
        return False, f"temporarily skipped: {reason}"
    if spec.provider == "ollama":
        return (True, "") if st.ollama_enabled else (False, "Ollama is disabled")
    attr, env = KEYS[spec.provider]
    if not getattr(st, attr).strip():
        return False, f"{env} is not configured on the server"
    until, reason = _blocked.get(spec.provider, (0.0, ""))
    return (False, f"temporarily skipped: {reason}") if time.monotonic() < until else (True, "")


def get_model(key: str) -> ModelSpec | None:
    return next((m for m in all_models() if m.key == key), None)
