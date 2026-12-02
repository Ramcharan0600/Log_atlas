import { useEffect, useRef, useState } from "react";
import { api, errMsg } from "../services/api";
import { Run } from "../types";
import { Badge, ErrorBox } from "./ui";

const ACTIVE = ["queued", "running"];

/** Polls one workflow run until it stops; `onDone` fires once per run. */
export function useRun(runId: number | null, onDone?: (r: Run) => void) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const done = useRef(onDone); done.current = onDone;
  useEffect(() => {
    setRun(null); setError(null);
    if (!runId) return;
    let live = true; let t: ReturnType<typeof setTimeout>;
    const tick = () => api.get<Run>(`/ai/runs/${runId}`).then((r) => {
      if (!live) return;
      setRun(r.data); setError(null);
      if (ACTIVE.includes(r.data.status)) t = setTimeout(tick, 1500); else done.current?.(r.data);
    }).catch((e) => { if (live) { setError(errMsg(e)); t = setTimeout(tick, 4000); } });
    tick();
    return () => { live = false; clearTimeout(t); };
  }, [runId]);
  return { run, error, active: !!runId && (!run || ACTIVE.includes(run.status)) };
}

export const STATUS_LABEL: Record<string, string> = {
  queued: "Queued", running: "Running", completed: "Completed", needs_review: "Needs human review", needs_clarification: "Needs clarification", blocked: "Blocked", failed: "Failed",
};
const TONE: Record<string, string> = { ok: "text-accent", warning: "text-med", disagreement: "text-med", needs_review: "text-med", needs_clarification: "text-med", unavailable: "text-high", blocked: "text-crit", failed: "text-crit" };

export default function RunProgress({ run, error }: { run: Run | null; error?: string | null }) {
  if (error) return <ErrorBox msg={error} />;
  if (!run) return <p className="text-sm text-dim" role="status">Starting…</p>;
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex items-center gap-2 text-sm"><span className="h-title !mb-0">Workflow #{run.id}</span><span className={run.status === "completed" ? "text-accent" : ACTIVE.includes(run.status) ? "text-dim animate-pulse" : "text-med"}>{STATUS_LABEL[run.status] || run.status}</span></div>
      {run.error && <ErrorBox msg={run.error} />}
      <ol className="space-y-1">{run.stages.map((s, i) => (
        <li key={i} className="text-sm">
          <details><summary className="cursor-pointer flex flex-wrap gap-2 items-baseline"><span className="mono">{s.stage.replace(/_/g, " ")}</span><span className={`mono ${TONE[s.status] || "text-dim"}`}>{s.status.replace(/_/g, " ")}</span>
            {typeof s.detail?.model === "string" && <Badge v={s.detail.model} />}{s.detail?.cached === true && <Badge v="cached" />}</summary>
            <pre className="mono whitespace-pre-wrap break-words bg-bg p-2 rounded mt-1 max-h-64 overflow-auto">{JSON.stringify(s.detail, null, 2)}</pre></details>
        </li>))}</ol>
    </div>
  );
}
