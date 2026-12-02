"""Model-selection rules: task complexity, quality, latency, context size and cost -> ranked candidates with reasons."""
from __future__ import annotations

from dataclasses import dataclass

from app.ai.registry import ModelSpec, all_models, availability


@dataclass(frozen=True)
class TaskProfile:
    complexity: str
    min_quality: int
    max_output: int
    w_quality: float
    w_speed: float
    w_cost: float
    temperature: float = 0.2
    top_p: float = 0.9


TASKS: dict[str, TaskProfile] = {
    "solution": TaskProfile("high", 4, 2500, 3.0, 0.5, 0.5),
    "analysis": TaskProfile("high", 4, 3000, 3.0, 0.5, 0.5),
    "review": TaskProfile("medium", 3, 2000, 2.0, 2.0, 0.2, temperature=0.0),
    "arbitrate": TaskProfile("medium", 3, 1200, 2.0, 2.0, 0.2, temperature=0.0),
    "extract": TaskProfile("low", 3, 1800, 1.0, 1.5, 1.5, temperature=0.0),
    "answer": TaskProfile("low", 3, 1800, 1.5, 1.0, 1.0, temperature=0.0),
    "summarize": TaskProfile("low", 2, 1200, 0.5, 1.5, 2.0, temperature=0.1),
}
ECONOMY_THRESHOLD = 0.2  # share of budget left below which cost dominates the choice


def estimate_cost(spec: ModelSpec, input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * spec.price_in + output_tokens * spec.price_out) / 1_000_000


def select(task: str, input_tokens: int, *, mode: str = "auto", model_key: str | None = None, allow_fallback: bool = True,
           exclude: tuple[str, ...] = (), avoid_family: str | None = None, default_key: str | None = None, remaining_usd: float = float("inf"),
           remaining_share: float = 1.0) -> tuple[list[dict], list[dict]]:
    """Returns (candidates in the order to try, rejected with reason). Each candidate: {spec, reason, est_cost, score}."""
    p = TASKS[task]
    economy = remaining_share < ECONOMY_THRESHOLD
    usable, rejected = [], []
    for m in all_models():
        ok, why = availability(m)
        cost = estimate_cost(m, input_tokens, p.max_output)
        if m.key in exclude:
            why = "excluded: must be independent of the model already used"
        elif ok and input_tokens + p.max_output > m.context_tokens:
            why = f"input ~{input_tokens} + output {p.max_output} tokens exceeds the {m.context_tokens}-token context"
        elif ok and cost > 0 and cost > remaining_usd:
            why = f"estimated ${cost:.5f} exceeds the remaining budget ${max(remaining_usd, 0):.5f}"
        if why:
            rejected.append({"model": m.key, "reason": why})
            continue
        min_q = p.min_quality - (1 if economy else 0)
        # in economy mode quality counts for a quarter and cost four times as much
        score = p.w_quality * (0.25 if economy else 1) * m.quality + p.w_speed * m.speed - p.w_cost * (4 if economy else 1) * cost * 1000
        if m.quality < min_q:
            score -= 100  # below the quality bar: only used as a last-resort fallback
        independent = bool(avoid_family) and m.family != avoid_family
        if independent:
            score += 4
        reason = (f"auto: score {score:.1f} for '{task}' ({p.complexity} complexity; quality {m.quality}/5, speed {m.speed}/5, est. ${cost:.5f})"
                  + ("; below preferred quality" if m.quality < min_q else "") + ("; different model family from the generator" if independent else "")
                  + ("; economy mode, budget is low" if economy else ""))
        usable.append({"spec": m, "reason": reason, "est_cost": cost, "score": score})
    usable.sort(key=lambda c: -c["score"])
    if mode != "manual" or not model_key:
        return usable, rejected
    chosen = next((c for c in usable if c["spec"].key == model_key), None)
    others = [c for c in usable if c["spec"].key != model_key]
    dflt = None
    if default_key and default_key != model_key:
        dflt = next((c for c in others if c["spec"].key == default_key), None)
        if dflt:
            dflt["reason"] = f"default model: used because {model_key} failed; " + dflt["reason"]
        else:
            rejected.append({"model": default_key, "reason": next((r["reason"] for r in rejected if r["model"] == default_key), "unknown model")})
    chain = [dflt] if dflt else others if allow_fallback and not default_key else []
    if chosen:
        chosen["reason"] = f"manual: chosen by the user (est. ${chosen['est_cost']:.5f})"
        for c in chain:
            if c is not dflt:
                c["reason"] = f"fallback after {model_key} failed; " + c["reason"]
        return [chosen] + chain, rejected
    why = next((r["reason"] for r in rejected if r["model"] == model_key), "unknown model")
    if not chain:
        return [], [{"model": model_key, "reason": why}] + [r for r in rejected if r["model"] == default_key]
    for c in chain:
        c["reason"] = f"fallback: chosen model {model_key} unusable ({why}); " + c["reason"]
    return chain, rejected
