from typing import Literal

from pydantic import BaseModel, Field


class AnalysisConfig(BaseModel):
    """Validated, reproducible analysis configuration (stored with the job)."""
    features: Literal["tfidf", "embeddings"] = "tfidf"
    algorithm: Literal["dbscan", "hdbscan", "kmeans"] = "dbscan"
    eps: float = Field(0.0, ge=0, le=2, description="0 = estimate from the k-distance knee")
    min_samples: int = Field(3, ge=1, le=100)
    min_cluster_size: int = Field(5, ge=2, le=1000)
    n_clusters: int = Field(0, ge=0, le=200)
    sim_threshold: float = Field(0.5, gt=0, le=1)
    contamination: float = Field(0.02, gt=0, le=0.5)
    z_threshold: float = Field(3.0, ge=1, le=10)
    lowercase: bool = False
    keep_stack_trace: bool = False
    run_evaluation: bool = True
    evaluation_max_unique: int = Field(4000, ge=100, le=20000)
    mask_rules: str | None = Field(None, description="comma list of: email,phone,token,password,apikey,ip,identifier or 'none'")
    disabled_rules: list[str] = []
    auto_solutions: int = Field(0, ge=0, le=5, description="generate AI solutions for the N highest-scoring anomalies")
    ai_analysis: bool = Field(False, description="have a model review the whole analysis when it completes")
    model_mode: Literal["auto", "manual"] = "auto"
    generator: str | None = Field(None, max_length=120)
    verifier: str | None = Field(None, max_length=120)


class StartAnalysis(BaseModel):
    file_ids: list[int] = Field(min_length=1, max_length=20)
    config: AnalysisConfig = AnalysisConfig()


class LoadDataset(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ColumnMapping(BaseModel):
    mapping: dict[str, str | None] = Field(description="log field -> CSV header, e.g. {'timestamp': 'Event Time', 'message': 'Description'}")


class ExperimentRequest(BaseModel):
    eps: float = Field(0.0, ge=0, le=2)
    min_samples: int = Field(3, ge=1, le=100)
    min_cluster_size: int = Field(5, ge=2, le=1000)
    n_clusters: int = Field(0, ge=0, le=200)
    max_unique: int = Field(4000, ge=100, le=20000)


class ModelChoice(BaseModel):
    """Which models to use. 'auto' applies the selection rules; 'manual' uses the chosen ones (optionally with fallback)."""
    model_mode: Literal["auto", "manual"] = "auto"
    generator: str | None = Field(None, max_length=120)
    verifier: str | None = Field(None, max_length=120)
    allow_fallback: bool = True  # False + no default_model = "None": if the chosen model fails the run fails with that model's error
    default_model: str | None = Field(None, max_length=120)  # tried only after the chosen model fails; if it fails too, the run fails with both errors
    max_evidence_tokens: int | None = Field(None, ge=150, le=20000)
    simulate: Literal["timeout", "rate_limit", "auth", "unavailable", "network", "malformed_json", "missing_field", "wrong_type", "invalid_value",
                      "disagreement", "unsafe_recommendation"] | None = None
    simulate_scope: Literal["first", "all"] = "first"


class IncidentOverrides(BaseModel):
    service: str | None = Field(None, max_length=120)
    onset_time: str | None = Field(None, max_length=60)
    severity: Literal["low", "medium", "high", "critical"] | None = None


class IncidentRequest(ModelChoice):
    job_id: int
    description: str = Field(min_length=5, max_length=120000)
    overrides: IncidentOverrides = IncidentOverrides()


class CompareRequest(BaseModel):
    anomaly_id: int
    models: list[str] = Field(min_length=2, max_length=4)


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class RoleChange(BaseModel):
    role: Literal["viewer", "engineer", "admin"]


class BudgetUpdate(BaseModel):
    project_limit_usd: float = Field(ge=0, le=10000)
    user_daily_limit_usd: float = Field(ge=0, le=10000)


class ActionCreate(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=80)


class Decision(BaseModel):
    approve: bool
    confirm: bool = False
    note: str = Field("", max_length=600)


class Closure(BaseModel):
    result: Literal["completed", "cancelled"]
    note: str = Field("", max_length=600)
