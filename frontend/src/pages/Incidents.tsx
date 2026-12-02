import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Play } from "lucide-react";
import { api, errMsg } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useJob } from "../hooks/useJob";
import { useApi } from "../hooks/useApi";
import ModelPicker, { choiceBody, useModelChoice } from "../components/ModelPicker";
import RunProgress, { useRun } from "../components/RunProgress";
import { ErrorBox, NeedJob, PageHeader } from "../components/ui";
import { IncidentResult } from "../types";
import { kindLabel } from "../utils/format";

export default function Incidents() {
  const { jobId } = useJob();
  const { can } = useAuth();
  const [text, setText] = useState(""); const [choice, setChoice] = useModelChoice();
  const [fix, setFix] = useState<{ service?: string; onset_time?: string; severity?: string }>({});
  const [runId, setRunId] = useState<number | null>(null); const [err, setErr] = useState("");
  const { run, error, active } = useRun(runId);
  const facets = useApi<{ services: string[] }>(jobId ? `/analysis/${jobId}/facets` : null);
  useEffect(() => { setRunId(null); setFix({}); }, [jobId]);
  const submit = async (overrides: object) => {
    setErr("");
    try { const r = await api.post<{ run_id: number }>("/incidents", { job_id: jobId, description: text, overrides, ...choiceBody(choice) }); setRunId(r.data.run_id); }
    catch (e) { setErr(errMsg(e)); }
  };
  const res = run && run.kind === "incident" && !active ? (run.result as unknown as IncidentResult) : null;
  const clean = Object.fromEntries(Object.entries(fix).filter(([, v]) => v));
  return (
    <div>
      <PageHeader title="Incident Intake" sub="Describe what you see in plain language. Two models extract the facts independently; missing or conflicting details are sent back to you instead of being guessed." />
      <NeedJob>
        <div className="grid lg:grid-cols-2 gap-4">
          <div className="space-y-4">
            <div className="card space-y-3">
              <label className="block text-sm"><div className="h-title">Incident description</div>
                <textarea className="input w-full min-h-40" maxLength={120000} value={text} onChange={(e) => { setText(e.target.value); setFix({}); }} placeholder="Example: payment-service started failing at 2026-03-14 12:10 with database timeouts. Severity is high. How many errors mention a timeout?" /></label>
              {facets.data && <p className="text-xs text-dim">Services in this analysis: {facets.data.services.slice(0, 12).join(", ") || "none"}</p>}
              <ModelPicker value={choice} onChange={setChoice} />
              <button className="btn-primary" disabled={!can("engineer") || active || text.trim().length < 5} onClick={() => submit({})}><Play size={15} />{active ? "Working…" : "Analyse incident"}</button>
              {!can("engineer") && <p className="text-sm text-dim">The engineer role is required.</p>}
              {err && <ErrorBox msg={err} />}
            </div>
            {runId && <div className="card"><RunProgress run={run} error={error} /></div>}
          </div>
          <div className="space-y-4">
            {!res && <div className="card text-sm text-dim">Results appear here.</div>}
            {res?.fields && (
              <div className="card"><div className="h-title">Extracted facts</div>
                <table className="tbl"><tbody>{Object.entries(res.fields).map(([k, v]) => <tr key={k}><td className="text-dim mono">{k}</td><td>{Array.isArray(v) ? v.join(", ") || "not stated" : v || <span className="text-dim">not stated / unresolved</span>}</td></tr>)}</tbody></table>
                {res.injection_flags.length > 0 && <p className="text-med text-xs mt-2">Possible prompt injection detected ({res.injection_flags.join(", ")}). It was treated as data.</p>}</div>)}
            {run?.status === "needs_clarification" && res && (
              <div className="card space-y-3 border-med/50"><div className="h-title">Clarification needed before anything proceeds</div>
                <ul className="list-disc pl-5 text-sm space-y-1">{res.clarification_questions?.map((q, i) => <li key={i}>{q.question}</li>)}</ul>
                <div className="grid sm:grid-cols-3 gap-2">
                  <label className="text-sm"><div className="text-dim mb-1">Service</div><select className="input w-full" value={fix.service || ""} onChange={(e) => setFix({ ...fix, service: e.target.value })}><option value="">—</option>{facets.data?.services.map((s) => <option key={s}>{s}</option>)}</select></label>
                  <label className="text-sm"><div className="text-dim mb-1">Start time</div><input type="datetime-local" className="input w-full" value={fix.onset_time || ""} onChange={(e) => setFix({ ...fix, onset_time: e.target.value })} /></label>
                  <label className="text-sm"><div className="text-dim mb-1">Severity</div><select className="input w-full" value={fix.severity || ""} onChange={(e) => setFix({ ...fix, severity: e.target.value })}><option value="">—</option>{["low", "medium", "high", "critical"].map((s) => <option key={s}>{s}</option>)}</select></label>
                </div>
                <p className="text-xs text-dim">If symptoms are missing or another value conflicts, edit the description above and analyse again.</p>
                <button className="btn-primary" disabled={!Object.keys(clean).length} onClick={() => submit({ ...res.confirmed_by_user, ...clean })}>Confirm and continue</button></div>)}
            {!!res?.contradictions?.length && (
              <div className="card"><div className="h-title">Conflicts found</div>{res.contradictions.map((c, i) => <div key={i} className="text-sm py-1.5 border-b border-line/60 last:border-0"><span className="mono text-med">{c.field}</span> {c.explanation}<div className="text-xs text-dim">{c.statements.join("  vs  ")} · detected by {c.detected_by}</div></div>)}</div>)}
            {!!res?.model_disagreements?.length && <div className="card"><div className="h-title">Model disagreement</div><pre className="mono whitespace-pre-wrap">{JSON.stringify(res.model_disagreements, null, 2)}</pre></div>}
            {!!res?.answers?.length && (
              <div className="card"><div className="h-title">Your questions</div>{res.answers.map((a, i) => <div key={i} className="text-sm py-1.5"><div className="font-semibold">{a.question}</div>{a.available ? <>{a.answer}<div className="mono text-dim">log ids {a.supporting_log_ids.join(", ")}</div></> : <span className="text-med">Unavailable: {a.note || "not available in the supplied logs"}</span>}</div>)}</div>)}
            {res?.related_anomalies && (
              <div className="card"><div className="h-title">Related anomalies: get the solution</div>
                {res.related_anomalies.length === 0 ? <p className="text-sm text-dim">No detected anomaly involves this service.</p> : res.related_anomalies.map((a) => <div key={a.id} className="text-sm py-1.5 border-b border-line/60 last:border-0"><Link className="text-accent" to={`/solve?id=${a.id}`}>{kindLabel(a.kind)} · how to overcome it →</Link><div className="text-xs text-dim">{a.reason}</div></div>)}</div>)}
          </div>
        </div>
      </NeedJob>
    </div>
  );
}
