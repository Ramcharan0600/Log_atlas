import { useEffect, useState } from "react";
import { api, errMsg } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useApi } from "../hooks/useApi";
import { useJob } from "../hooks/useJob";
import { useToast } from "../hooks/useToast";
import RunProgress, { useRun } from "../components/RunProgress";
import { Async, ErrorBox, PageHeader, Stat } from "../components/ui";
import { Anomaly, BudgetState, CompareRow, ModelCatalog } from "../types";
import { kindLabel } from "../utils/format";

const usd = (n: number) => `$${n.toFixed(n < 0.01 && n > 0 ? 5 : 3)}`;

export default function Models() {
  const { can } = useAuth(); const { notify } = useToast(); const { jobId, job } = useJob();
  const catalog = useApi<ModelCatalog>("/models");
  const budget = useApi<BudgetState>("/budget");
  const anomalies = useApi<{ items: Anomaly[] }>(jobId && job?.status === "completed" ? `/analysis/${jobId}/anomalies?page_size=50` : null);
  const [limits, setLimits] = useState({ project_limit_usd: 1, user_daily_limit_usd: 0.25 });
  const [picked, setPicked] = useState<string[]>([]); const [anomaly, setAnomaly] = useState(0); const [runId, setRunId] = useState<number | null>(null); const [err, setErr] = useState("");
  const { run, error, active } = useRun(runId, () => budget.reload());
  useEffect(() => { if (budget.data) setLimits({ project_limit_usd: budget.data.project_usd, user_daily_limit_usd: budget.data.user_daily_usd }); }, [budget.data]);
  useEffect(() => { setAnomaly(0); setRunId(null); }, [jobId]);
  const save = async () => { setErr(""); try { await api.put("/budget", limits); notify("Budget saved"); budget.reload(); catalog.reload(); } catch (e) { setErr(errMsg(e)); } };
  const compare = async () => {
    setErr("");
    try { const r = await api.post<{ run_id: number }>(`/analysis/${jobId}/compare`, { anomaly_id: anomaly, models: picked }); setRunId(r.data.run_id); }
    catch (e) { setErr(errMsg(e)); }
  };
  const rows = run && !active ? (run.result.rows as CompareRow[] | undefined) : undefined;
  return (
    <div className="space-y-4">
      <PageHeader title="Models & Budget" sub="Which models are available, how automatic selection chooses, what has been spent, and side-by-side comparison on a real anomaly." />
      {err && <ErrorBox msg={err} />}
      <Async state={budget}>{(b) => (
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Stat label="Project spend" value={usd(b.project_spent_usd)} /><Stat label="Project limit" value={usd(b.project_usd)} />
            <Stat label="Your spend today" value={usd(b.user_spent_today_usd)} /><Stat label="Remaining for you" value={usd(b.remaining_usd)} tone={b.remaining_share < 0.2 ? "text-med" : undefined} />
          </div>
          {can("admin") && <div className="card flex flex-wrap gap-3 items-end">
            {(["project_limit_usd", "user_daily_limit_usd"] as const).map((k) => <label key={k} className="text-sm"><div className="text-dim mb-1">{k === "project_limit_usd" ? "Project limit (USD)" : "Per-user daily limit (USD)"}</div><input type="number" min={0} step={0.01} className="input w-44" value={limits[k]} onChange={(e) => setLimits({ ...limits, [k]: Number(e.target.value) })} /></label>)}
            <button className="btn-primary" onClick={save}>Save budget</button><p className="text-xs text-dim">Paid calls that would exceed the budget are refused. Free local models stay usable.</p></div>}
          <div className="card overflow-x-auto"><div className="h-title">Usage by model (costs are estimates)</div>
            <table className="tbl"><thead><tr><th>Model</th><th>Calls</th><th>Input tokens</th><th>Output tokens</th><th>Est. cost</th><th>Cache hits</th><th>Failed</th><th>Avg latency</th></tr></thead>
              <tbody>{b.usage.map((u) => <tr key={u.model}><td className="mono">{u.model}</td><td>{u.calls}</td><td>{u.input_tokens.toLocaleString()}</td><td>{u.output_tokens.toLocaleString()}</td><td>{usd(u.estimated_cost_usd)}</td><td>{u.cache_hits}</td><td>{u.failed}</td><td>{u.avg_latency_ms ? `${u.avg_latency_ms} ms` : "—"}</td></tr>)}
                {b.usage.length === 0 && <tr><td colSpan={8} className="text-dim">No model calls yet.</td></tr>}</tbody></table></div>
        </div>)}</Async>
      <Async state={catalog}>{(c) => (
        <div className="space-y-4">
          <div className="card overflow-x-auto"><div className="h-title">Model gateway</div>
            <table className="tbl"><thead><tr><th>Compare</th><th>Model</th><th>Provider</th><th>Quality</th><th>Speed</th><th>Context</th><th>USD / 1M in · out</th><th>Status</th></tr></thead>
              <tbody>{c.models.map((m) => <tr key={m.key}><td><input type="checkbox" aria-label={`Compare ${m.label}`} disabled={!m.available || (!picked.includes(m.key) && picked.length >= 4)} checked={picked.includes(m.key)} onChange={(e) => setPicked(e.target.checked ? [...picked, m.key] : picked.filter((x) => x !== m.key))} /></td>
                <td>{m.label}<div className="mono text-dim">{m.model}{m.open_weight ? " · open weight" : ""}</div></td><td>{m.provider}</td><td>{m.quality}/5</td><td>{m.speed}/5</td><td>{m.context_tokens.toLocaleString()}</td><td>{m.price_in_per_m} · {m.price_out_per_m}</td><td className={m.available ? "text-accent" : "text-med"}>{m.available ? "available" : m.unavailable_reason}</td></tr>)}</tbody></table></div>
          <div className="card overflow-x-auto"><div className="h-title">Current automatic choice per task</div>
            <table className="tbl"><tbody>{Object.entries(c.auto_choice).map(([t, v]) => <tr key={t}><td className="mono">{t}</td><td className="mono">{v?.model || "none available"}</td><td className="text-xs text-dim">{v?.reason}</td></tr>)}</tbody></table></div>
        </div>)}</Async>
      <div className="card space-y-3"><div className="h-title">Compare models on one anomaly</div>
        <div className="flex flex-wrap gap-2 items-center">
          <select className="input max-w-md" aria-label="Anomaly" value={anomaly} onChange={(e) => setAnomaly(Number(e.target.value))}><option value={0}>Choose an anomaly…</option>{anomalies.data?.items.map((a) => <option key={a.id} value={a.id}>#{a.id} {kindLabel(a.kind)} ({a.score.toFixed(2)})</option>)}</select>
          <button className="btn-primary" disabled={!can("engineer") || !anomaly || picked.length < 2 || active} onClick={compare}>Compare {picked.length} model(s)</button>
          <span className="text-xs text-dim">Tick 2 to 4 models above.</span></div>
        {runId && <RunProgress run={run} error={error} />}
        {rows && <div className="overflow-x-auto"><table className="tbl"><thead><tr><th>Model</th><th>Valid</th><th>Category</th><th>Risk</th><th>Confidence</th><th>Latency</th><th>Tokens</th><th>Cost</th><th>Probable cause / error</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.model}><td className="mono">{r.model}</td><td className={r.valid ? "text-accent" : "text-crit"}>{r.valid ? "yes" : "no"}</td><td>{r.category || "—"}</td><td>{r.risk_level || "—"}</td><td>{r.confidence ?? "—"}</td><td>{r.latency_ms ? `${r.latency_ms} ms` : r.cached ? "cached" : "—"}</td><td>{r.valid ? `${r.input_tokens} / ${r.output_tokens}` : "—"}</td><td>{r.estimated_cost_usd != null ? usd(r.estimated_cost_usd) : "—"}</td><td className="text-xs max-w-sm">{r.probable_cause || r.error}</td></tr>)}</tbody></table></div>}
      </div>
    </div>
  );
}
