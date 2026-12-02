import { useState } from "react";
import { Link } from "react-router-dom";
import { api, errMsg } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useApi } from "../hooks/useApi";
import { useToast } from "../hooks/useToast";
import { Async, Badge, Empty, ErrorBox, PageHeader } from "../components/ui";
import { Action } from "../types";
import { fmtTime } from "../utils/format";

function Row({ a, reload }: { a: Action; reload: () => void }) {
  const { can, user } = useAuth();
  const { notify } = useToast();
  const [note, setNote] = useState(""); const [confirm, setConfirm] = useState(false); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const send = async (path: string, body: object) => {
    setBusy(true); setErr("");
    try { const r = await api.post<Action>(`/actions/${a.action_id}/${path}`, body); notify(`Action #${a.action_id} is now ${r.data.status}`); reload(); }
    catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <div className="card space-y-2">
      <div className="flex flex-wrap gap-2 items-center"><b>#{a.action_id}</b><Badge v={a.risk_level} /><span className="mono">{a.status.replace("_", " ")}</span>
        <span className="text-xs text-dim ml-auto">requested by {a.requested_by} · {fmtTime(a.created_at)} · <Link className="text-accent" to={`/anomalies?id=${a.anomaly_id}&job=${a.job_id}`}>anomaly</Link></span></div>
      <p className="text-sm">{a.title}</p>
      <details className="text-sm"><summary className="cursor-pointer text-dim">Steps and rollback</summary><ol className="list-decimal pl-5 mt-1">{a.steps.map((s, i) => <li key={i}>{s.action}</li>)}</ol><p className="mt-1"><b>Rollback:</b> {a.rollback_plan || "none"}</p></details>
      {a.decided_by && <p className="text-xs text-dim">{a.status === "rejected" ? "Rejected" : "Approved"} by {a.decided_by} · {fmtTime(a.decided_at)}{a.decision_note ? ` · ${a.decision_note}` : ""}</p>}
      {a.status === "pending_approval" && can("engineer") && (
        <div className="space-y-2 border-t border-line pt-2">
          <p className="text-xs text-dim">Requires the {a.requires_role} role.{["high", "critical"].includes(a.risk_level) && a.requested_by === user?.username ? " Someone other than you must approve it." : ""}</p>
          <input className="input w-full" placeholder="Decision note (optional)" aria-label="Decision note" value={note} onChange={(e) => setNote(e.target.value)} />
          <label className="text-sm flex items-center gap-2"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />I reviewed the steps and the rollback plan</label>
          <div className="flex gap-2"><button className="btn-primary" disabled={busy || !confirm} onClick={() => send("decision", { approve: true, confirm, note })}>Approve</button>
            <button className="btn-ghost" disabled={busy || !confirm} onClick={() => send("decision", { approve: false, confirm, note })}>Reject</button></div></div>)}
      {a.status === "approved" && can("engineer") && (
        <div className="flex gap-2 border-t border-line pt-2"><button className="btn-primary" disabled={busy} onClick={() => send("close", { result: "completed" })}>Mark completed</button><button className="btn-ghost" disabled={busy} onClick={() => send("close", { result: "cancelled" })}>Cancel</button></div>)}
      {err && <ErrorBox msg={err} />}
    </div>
  );
}

export default function Actions() {
  const state = useApi<Action[]>("/actions");
  return (
    <div>
      <PageHeader title="Remediation Actions" sub="Approved work items saved in the database. Atlas records decisions; people carry out the steps." />
      <Async state={state}>{(rows) => rows.length === 0
        ? <Empty title="No actions yet" text="Open an anomaly, generate a solution and create an action." action={<Link className="btn-primary" to="/anomalies">Go to anomalies</Link>} />
        : <div className="space-y-3">{rows.map((a) => <Row key={a.action_id} a={a} reload={state.reload} />)}</div>}</Async>
    </div>
  );
}
