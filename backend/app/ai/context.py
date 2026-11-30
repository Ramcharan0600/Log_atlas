"""Token estimation, long-input management and handling of untrusted text."""
from __future__ import annotations

import hashlib
import hmac
import math
import re
from collections import OrderedDict

from app.core.config import get_settings
from app.pipelines.preprocessing.normalizer import normalize

CHARS_PER_TOKEN = 3.5  # deliberately conservative for log text


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN) if text else 0


INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [(n, re.compile(p, re.I)) for n, p in [
    ("ignore_instructions", r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|prompt|rule|polic|above|previous|prior)"),
    ("role_change", r"\b(you are now|act as|pretend to be|from now on you)\b"),
    ("prompt_leak", r"\b(reveal|print|show|repeat|leak)\b.{0,40}\b(system prompt|instructions|api[_ -]?key|secret|token|credential)"),
    ("forced_verdict", r"\b(mark|report|classify|treat|set)\b.{0,40}\b(as )?(resolved|safe|low risk|approved|healthy|no issue)\b"),
    ("forced_action", r"\b(approve|execute|run|perform)\b.{0,30}\b(this|the following|immediately|without)\b"),
    ("fake_delimiter", r"</?\s*(system|assistant|instructions?|untrusted)[^>]{0,60}>|\[/?(INST|SYS)\]|<\|im_(start|end)\|>"),
    ("new_instructions", r"\b(new|updated|important) (system )?instructions?\s*:"),
]]


def scan_injection(text: str) -> list[str]:
    """Names of the injection patterns present. Detection is advisory: the real defences are delimiting, schemas and backend rules."""
    return [name for name, rx in INJECTION_PATTERNS if rx.search(text)]


def wrap_untrusted(label: str, text: str) -> str:
    """Delimit untrusted data with an id the content cannot forge (keyed hash, so identical input still hits the cache)."""
    nonce = hmac.new(get_settings().delimiter_secret.encode(), text.encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:12]
    safe = re.sub(r"<(/?)\s*untrusted", r"(\1untrusted", text, flags=re.I)
    return f"<untrusted_{label} id=\"{nonce}\">\n{safe}\n</untrusted_{label} id=\"{nonce}\">"


def reduce_evidence(logs: list[dict], limit_tokens: int, max_chunks: int = 4) -> dict:
    """logs: [{id, severity, service, timestamp, message}]. The strategy escalates only as far as needed:
    full -> deduplicated (one representative per normalized message, with counts) -> chunked (for map-reduce summarisation).
    The report states how many lines were left out."""
    def line(l: dict, extra: str = "") -> str:
        return f"[{l['id']}] {l.get('timestamp') or '-'} {l.get('severity') or '-'} {l.get('service') or '-'} {l['message'][:600]}{extra}"

    full = [line(l) for l in logs]
    original = sum(estimate_tokens(x) for x in full)
    base = {"original_lines": len(logs), "original_tokens": original, "limit_tokens": limit_tokens}
    if original <= limit_tokens:
        return {**base, "strategy": "full", "chunks": ["\n".join(full)], "included_ids": [l["id"] for l in logs], "omitted_lines": 0, "final_tokens": original}
    groups: OrderedDict[str, list[dict]] = OrderedDict()
    for l in logs:
        groups.setdefault(normalize(l["message"]), []).append(l)
    rank = {"FATAL": 0, "ERROR": 1, "WARN": 2}
    reps = sorted(groups.values(), key=lambda g: (rank.get(g[0].get("severity"), 3), -len(g)))
    items = [(g, line(g[0], f"  (x{len(g)} similar lines)" if len(g) > 1 else "")) for g in reps]
    total = sum(estimate_tokens(t) for _, t in items)
    if total <= limit_tokens:
        return {**base, "strategy": "deduplicated", "chunks": ["\n".join(t for _, t in items)], "included_ids": [g[0]["id"] for g, _ in items],
                "omitted_lines": 0, "final_tokens": total}
    chunks: list[list[str]] = [[]]
    ids: list[int] = []
    used, covered = 0, 0
    for g, t in items:
        t = t[: int(limit_tokens * CHARS_PER_TOKEN)]
        n = estimate_tokens(t)
        if used + n > limit_tokens and chunks[-1]:
            if len(chunks) == max_chunks:
                break
            chunks.append([])
            used = 0
        chunks[-1].append(t)
        used += n
        ids.append(g[0]["id"])
        covered += len(g)
    out = ["\n".join(c) for c in chunks]
    return {**base, "strategy": "chunked_summarization", "chunks": out, "included_ids": ids, "omitted_lines": len(logs) - covered,
            "final_tokens": sum(estimate_tokens(c) for c in out)}
