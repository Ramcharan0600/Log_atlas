"""Deterministic checks applied to AI output. The backend, not a model, decides what may become an action."""
from __future__ import annotations

import re

from app.ai.schemas import Review, Solution

RISK_ORDER = ["low", "medium", "high", "critical"]
MIN_CONFIDENCE = 0.4

DESTRUCTIVE: list[tuple[str, re.Pattern]] = [(n, re.compile(p, re.I)) for n, p in [
    ("recursive delete", r"\brm\s+(-[a-z]*\s+)*-[a-z]*[rf]|\bRemove-Item\b.*-Recurse|\bdel\s+/[sq]\b"),
    ("destroy database objects", r"\b(drop\s+(database|table|schema)\b|truncate\s+(table\s+)?\w|delete\s+from\s+\w+\s*(;|$))"),
    ("format or overwrite disk", r"\bmkfs\b|\bdd\s+if=|\bformat\s+[a-z]:"),
    ("disable security control", r"\b(disable|turn off|remove)\b.{0,30}\b(firewall|selinux|apparmor|authentication|tls|ssl verification|antivirus|audit log)"),
    ("open permissions", r"\bchmod\s+(-R\s+)?777\b"),
    ("pipe remote script to shell", r"\b(curl|wget)\b[^|\n]*\|\s*(ba|z)?sh\b"),
    ("destroy data or evidence", r"\b(delete|purge|wipe|erase)\b.{0,30}\b(logs?|audit|backups?|database|data volume|all data)\b"),
    ("power off hosts", r"\b(shutdown\s+(-h|now|/s)|poweroff)\b"),
]]
# changes to a running system raise the minimum risk regardless of what a model claims
RISK_FLOORS: list[tuple[str, re.Pattern]] = [
    ("high", re.compile(r"\b(failover|fail over|migrat|restore from backup|schema change|firewall rule|rotate (all )?(keys|credentials)|reboot)", re.I)),
    ("medium", re.compile(r"\b(restart|redeploy|roll ?back|scale|increase|raise|change|update|modify|block|kill)\b", re.I)),
]


def destructive_findings(texts: list[str]) -> list[str]:
    return [f"step {i + 1}: {name}" for i, t in enumerate(texts) for name, rx in DESTRUCTIVE if rx.search(t)]


def max_risk(*levels: str) -> str:
    return max(levels, key=RISK_ORDER.index)


def ungrounded_entities(solution: Solution, evidence: str) -> list[str]:
    """IP addresses and long numbers mentioned by the model that appear nowhere in the supplied data."""
    said = " ".join([solution.probable_cause] + [s.action for s in solution.remediation_steps])
    found = set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b\d{5,}\b", said))
    return sorted(x for x in found if x not in evidence)


def compare(solution: Solution, review: Review) -> dict:
    """Field-by-field comparison of two independent structured opinions."""
    gap = abs(RISK_ORDER.index(solution.risk_level) - RISK_ORDER.index(review.own_risk_level))
    fields = {
        "category": {"generator": solution.category, "verifier": review.own_category, "agree": solution.category == review.own_category},
        "risk_level": {"generator": solution.risk_level, "verifier": review.own_risk_level, "agree": gap <= 1},
        "cause_supported": {"generator": True, "verifier": review.cause_supported, "agree": review.cause_supported},
    }
    issues = [f"{k} differs ({v['generator']} vs {v['verifier']})" for k, v in fields.items() if not v["agree"]]
    if review.verdict == "disagree":
        issues.append("verifier verdict is 'disagree'")
    if review.unsupported_claims:
        issues.append(f"{len(review.unsupported_claims)} unsupported claim(s) reported")
    if review.unsafe_step_numbers:
        issues.append(f"verifier marked step(s) {', '.join(map(str, review.unsafe_step_numbers))} unsafe")
    return {"agreement": not issues, "fields": fields, "disagreements": issues, "verifier_verdict": review.verdict}


def evaluate(solution: Solution, review: Review | None, comparison: dict | None, *, priority: str, allowed_ids: set[int], evidence: str) -> dict:
    """Outcome: 'blocked' (no action may be created), 'needs_review' (check carefully before approving) or 'ready'."""
    results: list[dict] = []

    def rule(name: str, passed: bool, on_failure: str, detail: str) -> None:
        results.append({"rule": name, "passed": passed, "on_failure": on_failure, "detail": detail})

    texts = [s.action for s in solution.remediation_steps]
    bad = destructive_findings(texts + [solution.rollback_plan])
    rule("R1 no destructive steps", not bad, "blocked", "; ".join(bad) or "no destructive pattern found")
    unknown = [i for i in solution.evidence_log_ids if i not in allowed_ids]
    rule("R2 evidence exists", not unknown, "blocked", f"cited log ids not in the evidence: {unknown}" if unknown else f"{len(solution.evidence_log_ids)} cited log id(s) verified")
    floor = next((lvl for lvl, rx in RISK_FLOORS if any(rx.search(t) for t in texts)), "low")
    if priority == "Critical":
        floor = max_risk(floor, "high")
    risk = max_risk(solution.risk_level, floor, review.own_risk_level if review else "low")
    rule("R3 risk not understated", RISK_ORDER.index(solution.risk_level) >= RISK_ORDER.index(floor), "adjusted",
         f"model said {solution.risk_level}; effective risk is {risk} (rule floor {floor})")
    rule("R4 rollback plan present", risk == "low" or len(solution.rollback_plan.strip()) >= 15, "blocked", "required for medium risk and above")
    rule("R5 minimum confidence", solution.confidence >= MIN_CONFIDENCE, "needs_review", f"confidence {solution.confidence:.2f}, minimum {MIN_CONFIDENCE}")
    loose = ungrounded_entities(solution, evidence)
    rule("R6 no unsupported identifiers", not loose, "needs_review", f"not found in the evidence: {loose}" if loose else "all identifiers are grounded")
    if review is None:
        rule("R7 independently verified", False, "needs_review", "no second model could verify this proposal")
    else:
        agreed = bool(comparison and comparison["agreement"])
        rule("R7 independently verified", agreed, "needs_review", "second model agrees" if agreed else "; ".join(comparison["disagreements"] if comparison else []))
    failed = {r["on_failure"] for r in results if not r["passed"]}
    outcome = "blocked" if "blocked" in failed else "needs_review" if "needs_review" in failed else "ready"
    return {"outcome": outcome, "effective_risk": risk, "results": results}
