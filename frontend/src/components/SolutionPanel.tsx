import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { api, errMsg } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useAuth } from "../hooks/useAuth";
import { useToast } from "../hooks/useToast";
import { AnomalySolutions, ModelCatalog, Solution } from "../types";
import ModelPicker, { choiceBody, useModelChoice } from "./ModelPicker";
import RunProgress, { useRun } from "./RunProgress";
import { Badge, ErrorBox, Skeleton } from "./ui";

const OUTCOME: Record<Solution["outcome"], [string, string]> = {
  ready: ["Verified: ready for an action", "border-accent/50 text-accent"], needs_review: ["Needs admin review", "border-med/50 text-med"], blocked: ["Blocked by business rules", "border-crit/50 text-crit"],
};
const newKey = () => `ui-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

function SolutionCard({ s, onAction, canAct, hasOpen }: { s: Solution; onAction: () => void; canAct: boolean; hasOpen: boolean }) {
  const { notify } = useToast();
  const [key] = useState(newKey); // one key per card: double clicks replay the same request instead of creating a second action
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const c = s.content;
  const create = async () => {
    setBusy(true); setErr("");
    try { const r = await api.post<{ action_id: number; replayed: boolean; requires_role: string }>(`/solutions/${s.id}/actions`, { idempotency_key: key }); notify(r.data.replayed ? `Action #${r.data.action_id} already exists` : `Action #${r.data.action_id} saved; awaiting ${r.data.requires_role} approval`); onAction(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };
  const [label, tone] = OUTCOME[s.outcome];
  return (
    <div className="space-y-3">
      <div className={`border rounded-md px-3 py-2 text-sm font-semibold ${tone}`}>{label}</div>
      {c.requested_model && c.requested_model !== s.generator_model && <div className="text-med text-sm">Your chosen model {c.requested_model} failed, so {s.generator_model} answered.</div>}
      <div className="flex flex-wrap gap-2 items-center text-xs text-dim"><Badge v={s.effective_risk} title="Effective risk after backend rules" /><span>confidence {Math.round(c.confidence * 100)}%</span><span>by <span className="mono">{s.generator_model}</span></span><span>verified by <span className="mono">{s.verifier_model || "no model"}</span></span></div>
      {c.simulated.length > 0 && <div className="text-med text-xs">SIMULATED for evaluation: {c.simulated.join("; ")}</div>}
      {c.injection_flags.length > 0 && <div className="text-med text-xs">Possible prompt injection found in {c.injection_flags.length} log line(s). It was treated as data.</div>}
      <div><div className="h-title">Probable cause (unconfirmed)</div><p className="text-sm">{c.probable_cause}</p><p className="mono text-dim mt-1">category {c.category} · evidence log ids {c.evidence_log_ids.join(", ")}</p></div>
      <div><div className="h-title">How to overcome it</div><ol className="list-decimal pl-5 text-sm space-y-1.5">{c.remediation_steps.map((x, i) => <li key={i}>{x.action}<div className="text-xs text-dim">Expected: {x.expected_result}</div></li>)}</ol></div>
      <div><div className="h-title">Rollback plan</div><p className="text-sm">{c.rollback_plan || "None given."}</p></div>
      <div><div className="h-title">Confirm the fix</div><ul className="list-disc pl-5 text-sm">{c.verification_steps.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
      {c.unavailable_information.length > 0 && <div><div className="h-title">Not available in the logs</div><ul className="list-disc pl-5 text-sm text-dim">{c.unavailable_information.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
      {s.comparison && (
        <div className="overflow-x-auto"><div className="h-title">Model comparison</div>
          <table className="tbl"><thead><tr><th>Field</th><th>Generator</th><th>Verifier</th><th>Match</th></tr></thead>
            <tbody>{Object.entries(s.comparison.fields).map(([k, v]) => <tr key={k}><td className="mono">{k}</td><td>{String(v.generator)}</td><td>{String(v.verifier)}</td><td className={v.agree ? "text-accent" : "text-crit"}>{v.agree ? "yes" : "no"}</td></tr>)}</tbody></table>
          {!s.comparison.agreement && <p className="text-xs text-med mt-1">{s.comparison.disagreements.join("; ")}</p>}
          {s.comparison.arbitration && <p className="text-xs text-dim mt-1">Third opinion ({s.comparison.arbitration.model}): {s.comparison.arbitration.category}, {s.comparison.arbitration.risk_level} risk; supports {s.comparison.arbitration.category_supports}.</p>}
          {s.review?.comments && <p className="text-xs text-dim mt-1">Reviewer: {s.review.comments}</p>}</div>)}
      <div><div className="h-title">Backend business rules</div><ul className="text-sm space-y-1">{s.rules.map((r) => <li key={r.rule} className="flex gap-2"><span className={r.passed ? "text-accent" : r.on_failure === "blocked" ? "text-crit" : "text-med"}>{r.passed ? "PASS" : "FAIL"}</span><span>{r.rule}<span className="text-xs text-dim block">{r.detail}</span></span></li>)}</ul></div>
      {err && <ErrorBox msg={err} />}
      {canAct && s.outcome !== "blocked" && !hasOpen && <button className="btn-primary" disabled={busy} onClick={create}>{busy ? "Saving…" : "Create remediation action"}</button>}
      <p className="text-xs text-dim">An action is a tracked, approved work item. Atlas does not run commands on any server.</p>
    </div>
  );
}

/** Everything about overcoming one anomaly: the model's verified proposal, saved actions and an offline fallback hint. */
export default function SolutionPanel({ jobId, anomalyId, showPicker = true }: { jobId: number; anomalyId: number; showPicker?: boolean }) {
  const { can } = useAuth();
  const state = useApi<AnomalySolutions>(`/analysis/${jobId}/anomalies/${anomalyId}/solutions`);
  const [choice, setChoice] = useModelChoice();
  const catalog = useApi<ModelCatalog>("/models");
  const [runId, setRunId] = useState<number | null>(null); const [err, setErr] = useState("");
  const { run, error, active } = useRun(runId, () => state.reload());
  const latest = state.data?.latest_run?.id;
  useEffect(() => { setRunId(null); setErr(""); }, [jobId, anomalyId]);
  useEffect(() => { if (latest && !runId) setRunId(latest); }, [latest, runId]);
  const start = async () => {
    setErr("");
    try { const r = await api.post<{ run_id: number }>(`/analysis/${jobId}/anomalies/${anomalyId}/solutions`, choiceBody(choice)); setRunId(r.data.run_id); }
    catch (e) { setErr(errMsg(e)); }
  };
  if (state.error) return <ErrorBox msg={state.error} retry={state.reload} />;
  const d = state.data;
  if (!d) return <Skeleton className="h-40" />;
  const open = d.actions.find((a) => a.status === "pending_approval" || a.status === "approved");
  const chosen = catalog.data?.models.find((m) => m.key === (choice.generator || catalog.data?.auto_choice.solution?.model))?.label;
  return (
    <div className="space-y-4">
      <div className="card space-y-3"><div className="h-title">How to overcome it: model solution</div>
        {can("engineer") ? (<>{showPicker && <ModelPicker value={choice} onChange={setChoice} />}
          <button className="btn-primary" disabled={active} onClick={start}><Sparkles size={15} />{active ? "Working…" : `${d.solutions.length ? "Ask again" : "Get solution"}${chosen ? ` from ${chosen}` : ""}`}</button></>)
          : <p className="text-sm text-dim">The engineer role is required to request a solution.</p>}
        {err && <ErrorBox msg={err} />}
        {runId && <RunProgress run={run} error={error} />}
        {open && <p className="text-sm">Action <Link className="text-accent" to="/actions">#{open.action_id}</Link> is {open.status.replace("_", " ")} for this anomaly.</p>}
        {d.solutions[0] && <div className="border-t border-line pt-3 space-y-3">
          {runId !== null && d.solutions[0].run_id !== runId && <div className="border border-med/50 text-med rounded-md px-3 py-2 text-sm">{active ? "Earlier solution, shown while the new one is being prepared." : `Earlier solution from workflow #${d.solutions[0].run_id}. The latest request did not produce a new one.`}</div>}
          <SolutionCard key={d.solutions[0].id} s={d.solutions[0]} canAct={can("engineer")} hasOpen={!!open} onAction={state.reload} />
        </div>}
      </div>
      <details className="card text-sm"><summary className="cursor-pointer text-dim">Offline hint (rule-based, not from a model): {d.playbook.title}</summary>
        <ol className="list-decimal pl-5 mt-2 space-y-1">{d.playbook.fix.map((x) => <li key={x}>{x}</li>)}</ol>
        <p className="text-xs text-dim mt-2">Fixed when: {d.playbook.verify} {d.playbook.note}</p></details>
    </div>
  );
}
