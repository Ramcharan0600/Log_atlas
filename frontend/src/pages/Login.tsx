import { FormEvent, useState } from "react";
import { useAuth } from "../hooks/useAuth";
import { ErrorBox, PageSkeleton } from "../components/ui";

export default function Login() {
  const { sign, error, checking } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setU] = useState(""); const [password, setP] = useState(""); const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => { e.preventDefault(); setBusy(true); await sign(mode, username.trim(), password); setBusy(false); };
  if (checking) return <div className="p-8"><PageSkeleton /></div>;
  return (
    <main className="min-h-screen grid place-items-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-3">
        <h1 className="text-2xl font-bold">Atlas</h1>
        <p className="text-sm text-dim">Verified multi-model log anomaly triage and remediation.</p>
        <label className="block text-sm"><div className="text-dim mb-1">Username</div><input className="input w-full" autoComplete="username" required minLength={3} value={username} onChange={(e) => setU(e.target.value)} /></label>
        <label className="block text-sm"><div className="text-dim mb-1">Password (8+ characters)</div><input className="input w-full" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={8} value={password} onChange={(e) => setP(e.target.value)} /></label>
        {error && <ErrorBox msg={error} />}
        <button className="btn-primary w-full justify-center" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
        <button type="button" className="text-sm text-dim hover:text-ink" onClick={() => setMode(mode === "login" ? "register" : "login")}>{mode === "login" ? "Need an account? Register" : "Have an account? Sign in"}</button>
        {mode === "register" && <p className="text-xs text-dim">New accounts are read-only until an admin grants the engineer role. If the server has no admin configured, the first account becomes the admin.</p>}
      </form>
    </main>
  );
}
