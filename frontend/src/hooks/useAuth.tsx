import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, errMsg, session } from "../services/api";
import { Role, User } from "../types";

type Ctx = { user: User | null; checking: boolean; error: string | null; sign: (mode: "login" | "register", username: string, password: string) => Promise<void>; logout: () => void; can: (role: Role) => boolean };
const AuthCtx = createContext<Ctx>({ user: null, checking: true, error: null, sign: async () => {}, logout: () => {}, can: () => false });
const RANK: Record<Role, number> = { viewer: 1, engineer: 2, admin: 3 };

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const logout = useCallback(() => { session.clear(); setUser(null); }, []);
  useEffect(() => {
    window.addEventListener("atlas:signed-out", logout);
    // asked even without a token: a server with sign-in turned off answers with its local user
    const hadToken = !!session.get();
    api.get<User>("/auth/me").then((r) => setUser(r.data))
      .catch((e) => { if (hadToken || e?.response?.status !== 401) setError(errMsg(e)); }) // a first visit is not an error
      .finally(() => setChecking(false));
    return () => window.removeEventListener("atlas:signed-out", logout);
  }, [logout]);
  const sign = useCallback(async (mode: "login" | "register", username: string, password: string) => {
    setError(null);
    try {
      const r = await api.post<{ token: string; user: User }>(`/auth/${mode}`, { username, password });
      session.set(r.data.token); setUser(r.data.user);
    } catch (e) { setError(errMsg(e)); }
  }, []);
  const can = useCallback((role: Role) => !!user && RANK[user.role] >= RANK[role], [user]);
  return <AuthCtx.Provider value={{ user, checking, error, sign, logout, can }}>{children}</AuthCtx.Provider>;
}
export const useAuth = () => useContext(AuthCtx);
