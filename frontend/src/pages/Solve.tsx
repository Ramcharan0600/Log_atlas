import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ScanSearch } from "lucide-react";
import { api, errMsg } from "../services/api";
import { useApi } from "../hooks/useApi";
import { useAuth } from "../hooks/useAuth";
import { useJob } from "../hooks/useJob";
import ModelPicker, { choiceBody, useModelChoice } from "../components/ModelPicker";
import RunProgress, { useRun } from "../components/RunProgress";
import SolutionPanel from "../components/SolutionPanel";
import { Async, Badge, Empty, ErrorBox, NeedJob, PageHeader } from "../components/ui";
import { Anomaly, LogAnalysisResult, Run } from "../types";
import { kindLabel } from "../utils/format";

const STATE = { healthy: "text-accent", degraded: "text-med", critical: "text-crit" };

function LogAnalysis({ jobId, onSolve }: { jobId: number; onSolve: (anomalyId: number) => void }) {
  const { can } = useAuth();
  const [choice] = useModelChoice();
  const previous = useApi<Run[]>(`/ai/runs?job_id=${jobId}&kind=analysis&limit=1`);
  const [runId, setRunId] = useState<number | null>(null); const [err, setErr] = useState("");
  const { run, error, active } = useRun(runId);
  const latest = previous.data?.[0]?.id;
  useEffect(() => { if (latest && !runId) setRunId(latest); }, [latest, runId]);
  const start = async () => {
    setErr("");
    try { const r = await api.post<{ run_id: number }>(`/analysis/${jobId}/ai-analysis`, choiceBody(choice)); setRunId(r.data.run_id); }
    catch (e) { setErr(errMsg(e)); }
  };
  const res = run?.status === "completed" ? (run.result as unknown as LogAnalysisResult) : null;
  return (
    <section className="card space-y-3">
      <div className="h-title">1 · AI log analysis</div>
      <button className="btn-primary" disabled={!can("engineer") || active} onClick={start}><ScanSearch size={15} />{active ? "The model is reading the logs…" : res ? "Analyse again" : "Analyse these logs"}</button>
      {!can("engineer") && <p className="text-sm text-dim">The engineer role is required.</p>}
      {err && <ErrorBox msg={err} />}
      {runId && <RunProgress run={run} error={error} />}
      {res && (
        <div className="space-y-3 border-t border-line pt-3">
          <p className="text-xs text-dim">Written by <span className="mono">{res.model}</span>{res.cached ? " (cached)" : ""}. A single-model review: confirm a problem by requesting its solution, which a second model checks.</p>
          {res.requested_model && res.requested_model !== res.model && <p className="text-sm text-med">Your chosen model {res.requested_model} failed, so {res.model} answered.</p>}
          <p className="text-sm"><b className={`uppercase ${STATE[res.report.overall_status]}`}>{res.report.overall_status}</b>: {res.report.summary}</p>
          {res.unverified_figures.length > 0 && <p className="text-xs text-med">Figures not found in the supplied data, treat with caution: {res.unverified_figures.join(", ")}</p>}
          {res.report.problems.map((p, i) => (
            <div key={i} className="border border-line rounded-md p-3 space-y-1">
              <div className="flex gap-2 items-center flex-wrap"><Badge v={p.severity} /><b className="text-sm">{p.title}</b><span className="mono text-dim">{p.category}</span></div>
              <p className="text-sm">{p.explanation}</p><p className="text-sm"><b>Next action:</b> {p.recommended_action}</p><p className="mono text-dim">log ids {p.log_ids.join(", ")}</p>
              <div className="flex gap-2 flex-wrap">{p.anomaly_ids.map((id) => <button key={id} className="btn-ghost !py-1" onClick={() => onSolve(id)}>Solve anomaly #{id}</button>)}</div>
            </div>))}
          {res.report.unavailable_information.length > 0 && <p className="text-xs text-dim">Not available in the logs: {res.report.unavailable_information.join("; ")}</p>}
        </div>)}
    </section>
  );
}

export default function Solve() {
  const { jobId } = useJob();
  const [choice, setChoice] = useModelChoice();
  const [params] = useSearchParams();
  const linked = Number(params.get("id")) || null;
  const [sel, setSel] = useState<number | null>(linked);
  const list = useApi<{ items: Anomaly[]; total: number }>(jobId ? `/analysis/${jobId}/anomalies?page_size=100` : null);
  useEffect(() => { setSel(linked); }, [linked, jobId]);
  const solve = (id: number) => { setSel(id); setTimeout(() => document.getElementById("solve-anomalies")?.scrollIntoView({ behavior: "smooth" }), 0); };
  return (
    <div className="space-y-4">
      <PageHeader title="AI Analyse & Solve" sub="Choose a model by name or leave it automatic. It analyses the logs and proposes how to overcome each anomaly; a second model checks every solution." />
      <NeedJob>{jobId && (<>
        <section className="card space-y-2"><div className="h-title">Models</div><div className="max-w-2xl"><ModelPicker value={choice} onChange={setChoice} /></div></section>
        <LogAnalysis key={jobId} jobId={jobId} onSolve={solve} />
        <div id="solve-anomalies" className="grid lg:grid-cols-5 gap-4 scroll-mt-16">
          <section className="card lg:col-span-2 self-start min-w-0"><div className="h-title">2 · Choose an anomaly</div>
            <Async state={list}>{(d) => d.items.length === 0 ? <p className="text-sm text-dim">No anomalies were detected.</p> : (
              <div className="max-h-[70vh] overflow-auto">{d.items.map((a) => (
                <button key={a.id} onClick={() => setSel(a.id)} aria-pressed={sel === a.id} className={`w-full text-left border-b border-line py-2 px-2 ${sel === a.id ? "bg-accent/10" : "hover:bg-line/40"}`}>
                  <div className="flex gap-2 items-center"><Badge v={a.severity} /><span className="mono">#{a.id} {kindLabel(a.kind)}</span><span className="ml-auto text-xs text-dim">{a.score.toFixed(2)}</span></div>
                  <div className="text-xs text-dim mt-1">{a.cluster_name ? `${a.cluster_name}: ` : ""}{a.reason}</div></button>))}</div>)}</Async>
          </section>
          <div className="lg:col-span-3 space-y-2 min-w-0"><div className="h-title">3 · Solution</div>
            {sel ? <SolutionPanel key={`${jobId}-${sel}`} jobId={jobId} anomalyId={sel} showPicker={false} /> : <Empty title="Select an anomaly" text="The selected model will explain how to overcome it." />}
          </div>
        </div>
      </>)}</NeedJob>
    </div>
  );
}
