from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.utcnow()


class User(Base):
    """Reserved for multi-user deployments (authentication is not enforced in this version)."""
    __tablename__ = "users"
    user_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    file_id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(600))
    size_bytes: Mapped[int] = mapped_column(Integer)
    encoding: Mapped[str | None] = mapped_column(String(40))
    detected_format: Mapped[str | None] = mapped_column(String(60))
    dataset_name: Mapped[str | None] = mapped_column(String(120))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    labels_path: Mapped[str | None] = mapped_column(String(600))  # sidecar ground-truth labels
    column_map: Mapped[dict | None] = mapped_column(JSON)  # CSV only: log field -> CSV header chosen by the user
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    job_id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(600))
    dataset_name: Mapped[str | None] = mapped_column(String(120))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    file_ids: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    stage: Mapped[str] = mapped_column(String(80), default="Queued")
    error: Mapped[str | None] = mapped_column(Text)
    total_logs: Mapped[int] = mapped_column(Integer, default=0)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    processing_started: Mapped[datetime | None] = mapped_column(DateTime)
    processing_completed: Mapped[datetime | None] = mapped_column(DateTime)


class LogTemplate(Base):
    __tablename__ = "log_templates"
    template_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    local_id: Mapped[int] = mapped_column(Integer)  # id within the job (Drain cluster id)
    template_text: Mapped[str] = mapped_column(Text)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # parameter examples etc.
    __table_args__ = (Index("ix_tpl_job_local", "job_id", "local_id"),)


class Cluster(Base):
    __tablename__ = "clusters"
    cluster_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    local_id: Mapped[int] = mapped_column(Integer)  # label within job
    cluster_name: Mapped[str] = mapped_column(String(200))
    cluster_size: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(10))
    priority: Mapped[str] = mapped_column(String(10), index=True)
    priority_score: Mapped[float] = mapped_column(Float)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime)
    is_anomalous: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)  # keywords, services, trend, related, reps, factors, template
    __table_args__ = (Index("ix_cluster_job_local", "job_id", "local_id"),)


class LogEntry(Base):
    __tablename__ = "logs"
    log_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime)
    severity: Mapped[str] = mapped_column(String(10))
    service: Mapped[str | None] = mapped_column(String(120))
    component: Mapped[str | None] = mapped_column(String(160))
    host: Mapped[str | None] = mapped_column(String(160))
    ip: Mapped[str | None] = mapped_column(String(64))
    pid: Mapped[str | None] = mapped_column(String(32))
    thread: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(80))
    error_code: Mapped[str | None] = mapped_column(String(32))
    original_message: Mapped[str] = mapped_column(Text)
    normalized_message: Mapped[str] = mapped_column(Text)
    template_id: Mapped[int | None] = mapped_column(Integer)  # local template id
    cluster_id: Mapped[int | None] = mapped_column(Integer)  # local cluster label
    anomaly_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly_score: Mapped[float] = mapped_column(Float, default=0.0)
    cluster_truth: Mapped[str | None] = mapped_column(String(120))
    anomaly_truth: Mapped[str | None] = mapped_column(String(20))
    __table_args__ = (Index("ix_log_job_cluster", "job_id", "cluster_id"), Index("ix_log_job_sev", "job_id", "severity"),
                      Index("ix_log_job_ts", "job_id", "timestamp"), Index("ix_log_job_service", "job_id", "service"))


class Anomaly(Base):
    __tablename__ = "anomalies"
    anomaly_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    log_id: Mapped[int | None] = mapped_column(Integer)  # representative log
    cluster_id: Mapped[int | None] = mapped_column(Integer)  # local cluster label
    kind: Mapped[str] = mapped_column(String(40))
    anomaly_score: Mapped[float] = mapped_column(Float)
    detection_reason: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime)
    severity: Mapped[str] = mapped_column(String(10), default="Medium")
    impact: Mapped[str] = mapped_column(Text, default="")
    log_ids: Mapped[list] = mapped_column(JSON, default=list)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Insight(Base):
    __tablename__ = "insights"
    insight_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    cluster_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    hypothesis: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    suspected_causes: Mapped[list] = mapped_column(JSON, default=list)
    recommended_actions: Mapped[list] = mapped_column(JSON, default=list)
    confidence_level: Mapped[str] = mapped_column(String(30))
    related_clusters: Mapped[list] = mapped_column(JSON, default=list)
    timeline: Mapped[list] = mapped_column(JSON, default=list)
    disclaimer: Mapped[str] = mapped_column(Text, default="")


class Report(Base):
    __tablename__ = "reports"
    report_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    format: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)


class ModelExperiment(Base):
    __tablename__ = "model_experiments"
    experiment_id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="clustering")  # clustering | anomaly
    algorithm: Mapped[str] = mapped_column(String(40))
    feature_method: Mapped[str] = mapped_column(String(40))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    execution_time: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Account(Base):
    __tablename__ = "accounts"
    account_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10), default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AiRun(Base):
    """One multi-stage AI workflow execution with its stage-by-stage trace."""
    __tablename__ = "ai_runs"
    run_id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # solution | incident | compare
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    job_id: Mapped[int | None] = mapped_column(Integer, index=True)
    anomaly_id: Mapped[int | None] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(Integer)
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    stages: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class LlmCall(Base):
    """Every model call (and every refusal to call) with selection reason, validation result, usage and cost."""
    __tablename__ = "llm_calls"
    call_id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(Integer, index=True)
    job_id: Mapped[int | None] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    task: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(120))
    selection_reason: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(String(40))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20))  # pending | ok | invalid_output | error | cached | blocked | blocked_budget
    error_type: Mapped[str | None] = mapped_column(String(40))
    error_detail: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class LlmCache(Base):
    __tablename__ = "llm_cache"
    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    model: Mapped[str] = mapped_column(String(120))
    response: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Budget(Base):
    __tablename__ = "budgets"
    budget_id: Mapped[int] = mapped_column(primary_key=True)  # single row, id 1
    project_limit_usd: Mapped[float] = mapped_column(Float)
    user_daily_limit_usd: Mapped[float] = mapped_column(Float)
    updated_by: Mapped[str | None] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class SolutionRecord(Base):
    """A validated, rule-checked proposal for overcoming one anomaly."""
    __tablename__ = "solutions"
    solution_id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    anomaly_id: Mapped[int] = mapped_column(Integer, index=True)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    review: Mapped[dict | None] = mapped_column(JSON)
    comparison: Mapped[dict | None] = mapped_column(JSON)
    rules: Mapped[list] = mapped_column(JSON, default=list)
    outcome: Mapped[str] = mapped_column(String(16))  # ready | needs_review | blocked
    effective_risk: Mapped[str] = mapped_column(String(10))
    generator_model: Mapped[str] = mapped_column(String(120))
    verifier_model: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RemediationAction(Base):
    __tablename__ = "remediation_actions"
    action_id: Mapped[int] = mapped_column(primary_key=True)
    solution_id: Mapped[int] = mapped_column(Integer, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("analysis_jobs.job_id", ondelete="CASCADE"), index=True)
    anomaly_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    steps: Mapped[list] = mapped_column(JSON, default=list)
    rollback_plan: Mapped[str] = mapped_column(Text, default="")
    risk_level: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="pending_approval", index=True)
    requires_role: Mapped[str] = mapped_column(String(10), default="")  # unused: there is no sign-in
    requested_by: Mapped[str] = mapped_column(String(80))
    decided_by: Mapped[str | None] = mapped_column(String(80))
    decision_note: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    open_key: Mapped[str | None] = mapped_column(String(80), unique=True)  # set while open: one open action per anomaly
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    event_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str | None] = mapped_column(String(80))
    event: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str | None] = mapped_column(String(30))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(24), default="success")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
