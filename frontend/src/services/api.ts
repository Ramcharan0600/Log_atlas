import axios from "axios";

const base = (import.meta.env.VITE_API_URL || "") + "/api";
export const api = axios.create({ baseURL: base, timeout: 120000 });

const TOKEN = "atlas.token";
let memory = ""; // used when browser storage is unavailable
export const session = {
  get: () => { try { return localStorage.getItem(TOKEN) || memory; } catch { return memory; } },
  set: (t: string) => { memory = t; try { localStorage.setItem(TOKEN, t); } catch { /* storage unavailable */ } },
  clear: () => { memory = ""; try { localStorage.removeItem(TOKEN); } catch { /* storage unavailable */ } },
};
api.interceptors.request.use((c) => { const t = session.get(); if (t) c.headers.Authorization = `Bearer ${t}`; return c; });
api.interceptors.response.use(undefined, (e) => {
  if (e?.response?.status === 401 && !String(e.config?.url).startsWith("/auth/login")) window.dispatchEvent(new Event("atlas:signed-out"));
  return Promise.reject(e);
});

/** Extracts a user-safe message from an axios error (server never returns stack traces). */
export function errMsg(e: unknown): string {
  const ae = e as { response?: { data?: { detail?: unknown } }; message?: string };
  const d = ae?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x: { msg?: string }) => x.msg).filter(Boolean).join("; ");
  return ae?.message || "Request failed";
}
