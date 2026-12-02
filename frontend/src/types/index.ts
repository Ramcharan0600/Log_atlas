export type Job = {
  id: number; filename: string; dataset_name?: string | null; is_synthetic: boolean; status: "queued" | "running" | "completed" | "failed";
  progress: number; stage: string; error?: string | null; total_logs: number; config: Record<string, any>; stats: Record<string, any>;
  created_at: string; started_at?: string | null; completed_at?: string | null;
};
export type ClusterBrief = {
  id: number; local_id: number; name: string; size: number; severity: string; priority: string; priority_score: number; first_seen?: string | null;
  last_seen?: string | null; is_anomalous: boolean; keywords: string[]; services: Record<string, number>; template?: string; summary: string; trend_ratio?: number;
};
export type ClusterDetail = ClusterBrief & {
  representatives: string[]; levels: Record<string, number>; trend: { t: string; count: number }[]; related: { id: number; name: string; similarity: number }[];
  priority_factors: Record<string, number>; priority_explanation?: string; summary_source: string; n_unique_messages?: number; anomalies: Anomaly[];
};
export type Anomaly = {
  id: number; kind: string; score: number; reason: string; detected_at?: string | null; cluster?: number | null; cluster_name?: string | null;
  severity: string; impact: string; n_logs: number;
};
export type AnomalyDetail = Anomaly & { trend: { t: string; count: number }[]; logs: LogRow[] };
export type LogRow = {
  id: number; line_no: number; timestamp?: string | null; severity: string; service?: string | null; component?: string | null; host?: string | null; ip?: string | null;
  pid?: string | null; thread?: string | null; request_id?: string | null; error_code?: string | null; original_message: string; normalized_message: string;
  template_id?: number | null; template?: string | null; cluster_id?: number | null; cluster_pk?: number | null; cluster_name?: string | null; anomaly_flag: boolean; anomaly_score: number;
};
export type Page<T> = { total: number; page?: number; page_size?: number; items: T[] };
export type Insight = {
  id: number; title: string; hypothesis: string; summary: string; evidence: { type: string; text: string }[]; suspected_causes: string[]; recommendations: string[];
  confidence: string; timeline: { time: string; event: string }[]; disclaimer: string; cluster?: number | null; related_clusters: { id: number; name: string }[];
};
export type Summary = {
  job: Job; total_logs: number; n_clusters: number; critical: number; anomalies: number; n_templates: number; levels: Record<string, number>; services: Record<string, number>;
  error_services: Record<string, number>; time_range: string[]; top_clusters: ClusterBrief[]; recent_anomalies: Anomaly[]; recent_jobs: Job[]; is_synthetic: boolean;
};
export type Timeline = { freq: string | null; points: { t: string; total: number; errors: number; anomalies: number }[] };
export type GridRow = {
  features: string; feature_backend: string; algorithm: string; parameters?: Record<string, any>; metrics?: Record<string, number>;
  cluster_seconds?: number; feature_seconds?: number; peak_memory_mb?: number; error?: string;
};
export type Evaluation = {
  evaluation: {
    final?: Record<string, number>; final_after_noise_attachment?: Record<string, number>; feature_backend?: string; feature_note?: string; timings_s?: Record<string, number>;
    total_seconds?: number; logs_per_second?: number; has_cluster_labels?: boolean; has_anomaly_labels?: boolean; clustering_used?: Record<string, any>; raw_noise_ratio?: number;
    template_methods?: Record<string, Record<string, number>>; template_grouping_accuracy?: number;
    comparison?: { grid: GridRow[]; note?: string | null; warning?: string; supervised: boolean; evaluated_unique_messages: number; evaluated_logs: number };
    anomaly?: Record<string, Record<string, number>>; anomaly_note?: string;
  };
  is_synthetic: boolean; dataset: string; config: Record<string, any>;
  experiments: { id: number; kind: string; algorithm: string; features: string; parameters: Record<string, any>; metrics: Record<string, any>; execution_time: number; created_at: string }[];
};
export type DatasetInfo = {
  name: string; source: string; is_synthetic: boolean; license: string; labels: string; format: string; lines?: number | null; description: string;
  loaded_file_id?: number | null; available_offline: boolean;
};
export type Preview = {
  filename: string; encoding: string; detected_format: string; n_records: number; invalid_lines: number; timestamp_parse_rate: number;
  level_distribution_sample: Record<string, number>; has_ground_truth: boolean; rows: { line_no: number; timestamp?: string | null; level: string; service?: string | null; message: string }[];
};
export type ColumnInfo = {
  file_id: number; headers: string[]; sample_rows: Record<string, string>[]; fields: string[];
  suggested_mapping: Record<string, string>; current_mapping?: Record<string, string> | null;
};
export type UploadedItem = { file_id?: number; filename: string; size_bytes?: number; preview?: Preview; error?: string; dataset_name?: string | null; is_synthetic?: boolean };
export type Role = "viewer" | "engineer" | "admin";
export type User = { id: number; username: string; role: Role; auth_enabled?: boolean };
export type ModelInfo = {
  key: string; label: string; provider: string; model: string; open_weight: boolean; quality: number; speed: number; context_tokens: number;
  price_in_per_m: number; price_out_per_m: number; available: boolean; unavailable_reason?: string | null;
};
export type ModelCatalog = { models: ModelInfo[]; auto_choice: Record<string, { model: string; reason: string } | null>; fault_injection: boolean; max_evidence_tokens: number };
export type ModelChoice = {
  model_mode: "auto" | "manual"; generator: string | null; verifier: string | null; allow_fallback: boolean; default_model?: string | null;
  max_evidence_tokens?: number | null; simulate?: string | null; simulate_scope?: "first" | "all";
};
export type Run = {
  id: number; kind: string; status: string; job_id: number; anomaly_id?: number | null; error?: string | null; created_at: string;
  stages: { stage: string; status: string; detail: Record<string, any>; at: string }[]; result: Record<string, any>; request?: Record<string, any>;
};
export type Solution = {
  id: number; run_id: number; job_id: number; anomaly_id: number; outcome: "ready" | "needs_review" | "blocked"; effective_risk: string; generator_model: string; verifier_model?: string | null;
  content: {
    probable_cause: string; category: string; evidence_log_ids: number[]; remediation_steps: { action: string; expected_result: string }[]; rollback_plan: string;
    verification_steps: string[]; confidence: number; unavailable_information: string[]; injection_flags: unknown[]; simulated: string[]; requested_model?: string | null;
  };
  review?: { comments: string } | null;
  comparison?: {
    agreement: boolean; disagreements: string[]; fields: Record<string, { generator: unknown; verifier: unknown; agree: boolean }>;
    arbitration?: { model: string; category: string; risk_level: string; category_supports: string };
  } | null;
  rules: { rule: string; passed: boolean; on_failure: string; detail: string }[];
};
export type Action = {
  action_id: number; solution_id: number; job_id: number; anomaly_id: number; title: string; steps: { action: string; expected_result: string }[]; rollback_plan: string;
  risk_level: string; status: string; requires_role: Role; requested_by: string; decided_by?: string | null; decision_note?: string | null; created_at: string; decided_at?: string | null;
};
export type AnomalySolutions = {
  playbook: { title: string; fix: string[]; investigate: string[]; verify: string; note: string }; solutions: Solution[]; latest_run?: Run | null; actions: Action[];
};
export type IncidentResult = {
  fields?: Record<string, string | string[] | null>; injection_flags: string[]; confirmed_by_user: Record<string, string>;
  clarification_questions?: { field: string; question: string }[]; contradictions?: { field: string; statements: string[]; explanation: string; detected_by: string }[];
  model_disagreements?: unknown[]; answers?: { question: string; available: boolean; answer?: string | null; supporting_log_ids: number[]; note?: string }[];
  related_anomalies?: { id: number; kind: string; score: number; reason: string }[];
};
export type LogAnalysisResult = {
  model: string; requested_model?: string | null; cached: boolean; estimated_cost_usd: number; unverified_figures: string[];
  report: {
    overall_status: "healthy" | "degraded" | "critical"; summary: string; unavailable_information: string[];
    problems: { title: string; explanation: string; category: string; severity: string; anomaly_ids: number[]; log_ids: number[]; recommended_action: string }[];
  };
};
export type BudgetState = {
  project_usd: number; user_daily_usd: number; project_spent_usd: number; user_spent_today_usd: number; remaining_usd: number; remaining_share: number;
  usage: { model: string; calls: number; input_tokens: number; output_tokens: number; estimated_cost_usd: number; cache_hits: number; failed: number; avg_latency_ms?: number | null }[];
};
export type CompareRow = {
  model: string; valid: boolean; category?: string; risk_level?: string; confidence?: number; latency_ms?: number; input_tokens?: number; output_tokens?: number;
  estimated_cost_usd?: number; cached?: boolean; probable_cause?: string; error?: string;
};
export type LlmCall = {
  call_id: number; run_id?: number | null; task: string; model: string; selection_reason?: string | null; prompt_version: string; attempt: number; status: string;
  error_type?: string | null; error_detail?: string | null; input_tokens: number; output_tokens: number; estimated_cost: number; created_at: string;
};
export type AuditRow = { id: number; user?: string | null; event: string; entity?: string | null; entity_id?: number | null; outcome: string; detail: Record<string, unknown>; created_at: string };
