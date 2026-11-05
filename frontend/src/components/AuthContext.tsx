import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { onUnauthorized, setAccessToken } from "../auth";
import type { User } from "../types";

type Context = { user: User | null; loading: boolean; authenticate: (token: string, user: User) => void; logout: () => void };
const Auth = createContext<Context | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    onUnauthorized(() => { setAccessToken(null); setUser(null); });
    return () => onUnauthorized(null);
  }, []);
  const value = useMemo(() => ({
    user, loading,
    authenticate: (token: string, nextUser: User) => { setAccessToken(token); setUser(nextUser); },
    logout: () => { setAccessToken(null); setUser(null); },
  }), [user, loading]);
  return <Auth.Provider value={value}>{children}</Auth.Provider>;
}

export function useAuth() {
  const value = useContext(Auth);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}
