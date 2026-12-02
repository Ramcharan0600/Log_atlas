import { useSyncExternalStore } from "react";
import { useApi } from "../hooks/useApi";
import { ModelCatalog, ModelChoice, ModelInfo } from "../types";

const KEY = "atlas.modelChoice";
const AUTO: ModelChoice = { model_mode: "auto", generator: null, verifier: null, allow_fallback: true };
const PROVIDERS: Record<string, string> = { groq: "Groq", sarvam: "Sarvam AI", openrouter: "OpenRouter", huggingface: "Hugging Face", ollama: "Ollama (on this computer)" };

// one shared choice for every picker on screen, remembered in this browser; failure simulation is never remembered
const load = (): ModelChoice => { try { return { ...AUTO, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { return AUTO; } };
let current: ModelChoice = load();
const listeners = new Set<() => void>();
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };
const setShared = (c: ModelChoice) => {
  current = c;
  try { const { simulate, simulate_scope, max_evidence_tokens, ...keep } = c; void simulate; void simulate_scope; void max_evidence_tokens; localStorage.setItem(KEY, JSON.stringify(keep)); } catch { /* storage unavailable */ }
  listeners.forEach((f) => f());
};

export function useModelChoice() {
  return [useSyncExternalStore(subscribe, () => current), setShared] as const;
}

/** Request body. Choosing any model by name makes the request manual; otherwise the selection rules decide. */
export const choiceBody = (c: ModelChoice) => ({
  model_mode: c.generator || c.verifier ? "manual" : "auto", allow_fallback: c.allow_fallback, default_model: c.default_model || null, generator: c.generator || null, verifier: c.verifier || null,
  max_evidence_tokens: c.max_evidence_tokens || null, simulate: c.simulate || null, simulate_scope: c.simulate_scope || "first",
});

const FAULTS = ["timeout", "rate_limit", "auth", "unavailable", "network", "malformed_json", "missing_field", "wrong_type", "invalid_value", "disagreement", "unsafe_recommendation"];
const optionText = (m: ModelInfo) => `${m.label} · ${m.price_out_per_m ? `$${m.price_in_per_m}/$${m.price_out_per_m} per 1M` : "free"}${m.available ? "" : ` · unavailable (${m.unavailable_reason})`}`;

export default function ModelPicker({ value, onChange, advanced = true }: { value: ModelChoice; onChange: (c: ModelChoice) => void; advanced?: boolean }) {
  const { data, error } = useApi<ModelCatalog>("/models");
  const set = (p: Partial<ModelChoice>) => { const next = { ...value, ...p }; onChange({ ...next, model_mode: next.generator || next.verifier ? "manual" : "auto" }); };
  const label = (key?: string | null) => { const m = data?.models.find((x) => x.key === key); return m ? `${m.label} (${PROVIDERS[m.provider] || m.provider})` : key || ""; };
  const options = (taken?: string | null) => Object.entries(PROVIDERS).map(([p, name]) => {
    const list = data?.models.filter((m) => m.provider === p) ?? [];
    return list.length > 0 && <optgroup key={p} label={name}>{list.map((m) => <option key={m.key} value={m.key} disabled={!m.available || m.key === taken}>{optionText(m)}</option>)}</optgroup>;
  });
  const auto = data?.auto_choice.solution?.model;
  return (
    <fieldset className="space-y-2 min-w-0">
      {error && <p className="text-crit text-sm">{error}</p>}
      <label className="text-sm block"><div className="text-dim mb-1">Model for analysis and solutions</div>
        <select className="input w-full" value={value.generator || ""} onChange={(e) => set({ generator: e.target.value || null, verifier: e.target.value && e.target.value === value.verifier ? null : value.verifier })}>
          <option value="">Automatic{auto ? `: currently ${label(auto)}` : ""}</option>
          {options()}
        </select></label>
      <label className="text-sm block"><div className="text-dim mb-1">Second model that checks each solution</div>
        <select className="input w-full" value={value.verifier || ""} onChange={(e) => set({ verifier: e.target.value || null })}>
          <option value="">Automatic (always a different model)</option>
          {options(value.generator)}
        </select></label>
      {(value.generator || value.verifier) && (
        <label className="text-sm block"><div className="text-dim mb-1">Default model, used only if a model you chose fails</div>
          <select className="input w-full" value={value.default_model ? value.default_model : value.allow_fallback ? "__auto" : "__none"}
            onChange={(e) => { const v = e.target.value; set(v === "__none" ? { allow_fallback: false, default_model: null } : v === "__auto" ? { allow_fallback: true, default_model: null } : { allow_fallback: true, default_model: v }); }}>
            <option value="__none">None: if my model fails, show the error</option>
            <option value="__auto">Automatic: any other available model</option>
            {options()}
          </select>
          <div className="text-dim text-xs mt-1">If the default model fails too, you get the error from each model that was tried.</div></label>)}
      {advanced && data && (
        <details className="text-sm"><summary className="cursor-pointer text-dim">Advanced and evaluation options</summary>
          <div className="space-y-2 mt-2">
            <label className="block"><div className="text-dim mb-1">Evidence token limit (default {data.max_evidence_tokens})</div>
              <input type="number" min={150} max={20000} className="input w-full" placeholder={String(data.max_evidence_tokens)} value={value.max_evidence_tokens ?? ""} onChange={(e) => set({ max_evidence_tokens: e.target.value ? Number(e.target.value) : null })} /></label>
            {data.fault_injection && (<>
              <label className="block"><div className="text-dim mb-1">Simulate a failure (admin, for evaluation tasks)</div>
                <select className="input w-full" value={value.simulate || ""} onChange={(e) => set({ simulate: e.target.value || null })}><option value="">None</option>{FAULTS.map((f) => <option key={f} value={f}>{f}</option>)}</select></label>
              {value.simulate && <label className="flex items-center gap-2"><input type="checkbox" checked={value.simulate_scope === "all"} onChange={(e) => set({ simulate_scope: e.target.checked ? "all" : "first" })} />Apply to every attempt (shows controlled failure)</label>}
            </>)}
          </div></details>)}
    </fieldset>
  );
}
