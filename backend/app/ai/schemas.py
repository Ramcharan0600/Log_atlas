"""Strict output schemas. Every model response is validated against one of these before it is used."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["database", "memory", "storage", "network", "authentication", "latency", "application_defect", "availability", "hardware", "traffic_spike", "unknown"]
Risk = Literal["low", "medium", "high", "critical"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Step(Strict):
    action: str = Field(min_length=5, max_length=500)
    expected_result: str = Field(min_length=3, max_length=400)


class Solution(Strict):
    probable_cause: str = Field(min_length=10, max_length=900)
    category: Category
    evidence_log_ids: list[int] = Field(min_length=1, max_length=20)
    remediation_steps: list[Step] = Field(min_length=1, max_length=8)
    rollback_plan: str = Field(max_length=900)
    verification_steps: list[str] = Field(min_length=1, max_length=6)
    risk_level: Risk
    confidence: float = Field(ge=0, le=1)
    unavailable_information: list[str] = Field(max_length=10)


class Review(Strict):
    """Independent second opinion. The reviewer classifies without seeing the generator's category or risk."""
    own_category: Category
    own_risk_level: Risk
    cause_supported: bool
    unsupported_claims: list[str] = Field(max_length=10)
    unsafe_step_numbers: list[int] = Field(max_length=8)
    verdict: Literal["agree", "partial", "disagree"]
    confidence: float = Field(ge=0, le=1)
    comments: str = Field(max_length=900)


class Classification(Strict):
    category: Category
    risk_level: Risk
    reasoning: str = Field(max_length=600)


class Finding(Strict):
    text: str = Field(min_length=3, max_length=300)
    log_ids: list[int] = Field(max_length=15)


class ChunkSummary(Strict):
    findings: list[Finding] = Field(min_length=1, max_length=8)


class Contradiction(Strict):
    field: str = Field(max_length=60)
    statements: list[str] = Field(min_length=2, max_length=4)
    explanation: str = Field(max_length=300)


class IncidentExtraction(Strict):
    """Null means 'not stated'. Each value needs a verbatim quote from the description, which the backend checks."""
    service: str | None = Field(max_length=120)
    service_quote: str | None = Field(max_length=300)
    onset_time: str | None = Field(max_length=60)
    onset_quote: str | None = Field(max_length=300)
    severity: Risk | None
    severity_quote: str | None = Field(max_length=300)
    symptoms: list[str] = Field(max_length=10)
    impact: str | None = Field(max_length=400)
    contradictions: list[Contradiction] = Field(max_length=6)
    user_questions: list[str] = Field(max_length=6)


class Answer(Strict):
    question: str = Field(max_length=300)
    available: bool
    answer: str | None = Field(max_length=600)
    supporting_log_ids: list[int] = Field(max_length=15)


class AnswerSet(Strict):
    answers: list[Answer] = Field(min_length=1, max_length=6)


class Problem(Strict):
    title: str = Field(min_length=3, max_length=160)
    explanation: str = Field(min_length=10, max_length=600)
    category: Category
    severity: Risk
    anomaly_ids: list[int] = Field(max_length=12)
    log_ids: list[int] = Field(min_length=1, max_length=15)
    recommended_action: str = Field(min_length=5, max_length=500)


class LogAnalysis(Strict):
    overall_status: Literal["healthy", "degraded", "critical"]
    summary: str = Field(min_length=20, max_length=1200)
    problems: list[Problem] = Field(max_length=6)
    unavailable_information: list[str] = Field(max_length=10)


SCHEMAS = {c.__name__: c for c in (Solution, Review, Classification, ChunkSummary, IncidentExtraction, AnswerSet, LogAnalysis)}
