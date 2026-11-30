"""Deterministic rule-based cluster summaries from verified statistics. All LLM work goes through app/ai (single gateway)."""
from __future__ import annotations


def rule_summary(c: dict) -> str:
    parts = [f"{c['size']:,} log events share the pattern \"{c['template'][:110]}\"."]
    if c["services"]:
        top = list(c["services"].items())[:3]
        parts.append("Mostly from " + ", ".join(f"{s} ({n})" for s, n in top) + ".")
    parts.append(f"Highest severity band: {c['severity']}; priority: {c['priority']}.")
    if c["first_seen"]:
        parts.append(f"Observed between {c['first_seen']:%Y-%m-%d %H:%M} and {c['last_seen']:%Y-%m-%d %H:%M}.")
    if c["trend_ratio"] > 1.5:
        parts.append(f"Frequency in the second half of the window was {c['trend_ratio']:.1f}x the first half.")
    if c["is_anomalous"]:
        parts.append("Anomaly detectors flagged this cluster.")
    return " ".join(parts)
