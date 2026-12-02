"""Rule-based fix guidance: available instantly for every anomaly, even with no model, budget or network."""
from __future__ import annotations

from app.pipelines.root_cause.analyzer import categorize

REMEDIES: dict[str, dict] = {
    "Database connectivity / capacity": {"category": "database", "fix": ["Confirm the database is up and accepting connections.", "Compare active connections with the pool and server limits; fix connection leaks before raising limits.", "Identify slow or blocking queries and optimise or cancel them after review."], "verify": "Connection errors stop and latency returns to baseline."},
    "Memory exhaustion": {"category": "memory", "fix": ["Capture memory metrics and a heap dump before restarting.", "Roll back the most recent change if the growth started with it.", "Restart affected instances one at a time and set appropriate memory limits."], "verify": "Memory use stays below the limit through a full load cycle."},
    "Storage exhaustion / I-O failure": {"category": "storage", "fix": ["Find what is consuming the volume.", "Archive data that is confirmed unnecessary, or extend the volume.", "Fix log rotation and add a disk-usage alert."], "verify": "Free space is stable and write errors stop."},
    "Network / service discovery": {"category": "network", "fix": ["Check that the target service is running and listening.", "Test name resolution and connectivity from the affected host.", "Revert recent firewall, DNS or routing changes if they match the onset."], "verify": "Connections succeed consistently."},
    "Authentication / authorization": {"category": "authentication", "fix": ["Check expiry of credentials and certificates.", "Review recent permission changes.", "If attempts look hostile, rate-limit or block the source and rotate exposed credentials."], "verify": "Legitimate logins succeed and failures return to baseline."},
    "Upstream latency / timeouts": {"category": "latency", "fix": ["Identify the dependency that is slow.", "Check its load and the network path.", "Tune timeouts, retries with backoff and circuit breaking."], "verify": "Timeout rate returns to baseline."},
    "Application code defect": {"category": "application_defect", "fix": ["Locate the failing code path from the stack trace.", "Roll back the release if the errors began with it.", "Add a test that reproduces the input, fix the defect and redeploy."], "verify": "The exception no longer appears after deployment."},
    "Service unavailability": {"category": "availability", "fix": ["Check the health of the instances behind the endpoint.", "Restore capacity by restarting unhealthy instances one at a time.", "Review autoscaling and recent deployments."], "verify": "Health checks pass and 5xx responses stop."},
    "Hardware / kernel fault": {"category": "hardware", "fix": ["Run hardware diagnostics on the named nodes.", "Drain workloads from faulty nodes.", "Open a replacement request."], "verify": "No new hardware errors appear."},
}
GENERIC = {"category": "unknown", "fix": ["Read the representative log lines and the extracted template.", "Correlate the onset with deployments and infrastructure changes.", "Reproduce in a test environment before changing production."], "verify": "The pattern stops recurring."}


def playbook_for(text: str) -> dict:
    name, investigate = categorize(text)
    r = REMEDIES.get(name, GENERIC)
    return {"title": name, "category": r["category"], "investigate": investigate, "fix": r["fix"], "verify": r["verify"],
            "note": "Rule-based guidance from keyword matching. It is not verified for this specific incident."}
