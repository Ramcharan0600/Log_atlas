import { useState } from "react";
import { api, errMsg } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useApi } from "../hooks/useApi";
import { Async, Empty, ErrorBox, PageHeader } from "../components/ui";
import { AuditRow, LlmCall, Role, User } from "../types";
import { fmtTime } from "../utils/format";

function Calls() {
  const state = useApi<LlmCall[]>("/ai/calls?limit=200");
  return <Async state={state}>{(rows) => (
    <div className="card overflow-x-auto"><table className="tbl"><thead><tr><th>Time</th><th>Run</th><th>Stage</th><th>Model</th><th>Prompt</th><th>Try</th><th>Result</th><th>Tokens</th><th>Cost</th><th>Selection reason / error</th></tr></thead>
      <tbody>{rows.map((c) => <tr key={c.call_id}><td className="mono text-dim whitespace-nowrap">{fmtTime(c.created_at)}</td><td>{c.run_id}</td><td className="mono">{c.task}</td><td className="mono">{c.model}</td><td className="mono">{c.prompt_version}</td><td>{c.attempt}</td>
        <td className={c.status === "ok" || c.status === "cached" ? "text-accent" : "text-med"}>{c.status}{c.error_type && c.error_type !== c.status ? ` (${c.error_type})` : ""}</td><td>{c.input_tokens}/{c.output_tokens}</td><td>${c.estimated_cost.toFixed(5)}</td><td className="text-xs text-dim max-w-md break-words">{c.error_detail || c.selection_reason}</td></tr>)}</tbody></table></div>)}</Async>;
}

function Events() {
  const state = useApi<AuditRow[]>("/ai/audit?limit=200");
  return <Async state={state}>{(rows) => (
    <div className="card overflow-x-auto"><table className="tbl"><thead><tr><th>Time</th><th>User</th><th>Event</th><th>Entity</th><th>Outcome</th><th>Detail</th></tr></thead>
      <tbody>{rows.map((e) => <tr key={e.id}><td className="mono text-dim whitespace-nowrap">{fmtTime(e.created_at)}</td><td>{e.user || "—"}</td><td className="mono">{e.event}</td><td>{e.entity ? `${e.entity} #${e.entity_id}` : "—"}</td><td className={e.outcome === "success" || e.outcome === "completed" ? "text-accent" : "text-med"}>{e.outcome}</td><td className="mono text-dim max-w-md break-words">{JSON.stringify(e.detail)}</td></tr>)}</tbody></table></div>)}</Async>;
}

function Users() {
  const { user } = useAuth();
  const state = useApi<User[]>("/auth/users");
  const [err, setErr] = useState("");
  const change = async (id: number, role: Role) => { setErr(""); try { await api.put(`/auth/users/${id}/role`, { role }); state.reload(); } catch (e) { setErr(errMsg(e)); } };
  return <>{err && <ErrorBox msg={err} />}<Async state={state}>{(rows) => (
    <div className="card overflow-x-auto"><table className="tbl"><thead><tr><th>User</th><th>Role</th></tr></thead>
      <tbody>{rows.map((u) => <tr key={u.id}><td>{u.username}</td><td><select className="input !py-1" aria-label={`Role for ${u.username}`} disabled={u.id === user?.id} value={u.role} onChange={(e) => change(u.id, e.target.value as Role)}><option>viewer</option><option>engineer</option><option>admin</option></select></td></tr>)}</tbody></table></div>)}</Async></>;
}

export default function Audit() {
  const { can } = useAuth();
  const [tab, setTab] = useState<"calls" | "events" | "users">("calls");
  if (!can("engineer")) return <Empty title="Restricted" text="The engineer or admin role is required to view the audit trail." />;
  const tabs: [typeof tab, string][] = [["calls", "Model calls"], ...(can("admin") ? [["events", "Audit events"], ["users", "Users & roles"]] as [typeof tab, string][] : [])];
  return (
    <div className="space-y-4">
      <PageHeader title="Audit Trail" sub="Every model call, validation result, refusal and business action." />
      <div className="flex gap-1">{tabs.map(([k, l]) => <button key={k} className={tab === k ? "btn-primary" : "btn-ghost"} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "calls" ? <Calls /> : tab === "events" ? <Events /> : <Users />}
    </div>
  );
}
