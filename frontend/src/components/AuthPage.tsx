import { useState } from "react";
import { ApiError, login, register } from "../api";
import type { User } from "../types";
import { Button, Card, Input, SectionHeader } from "./ui";

type Props = { mode: "login" | "register"; onAuthenticated: (token: string, user: User) => void; onModeChange: () => void };

export function AuthPage({ mode, onAuthenticated, onModeChange }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      if (mode === "register") {
        const user = await register(email, password);
        const result = await login(email, password);
        onAuthenticated(result.access_token, user);
      } else {
        const result = await login(email, password);
        onAuthenticated(result.access_token, result.user);
      }
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Authentication failed.");
    } finally { setBusy(false); }
  }
  return <main className="grid min-h-screen place-items-center bg-canvas p-4"><Card className="w-full max-w-md p-6 sm:p-8"><SectionHeader eyebrow="RAGScope" title={mode === "login" ? "Sign in" : "Create account"} description="Use your account to access your private research workspace." /><form className="mt-6 space-y-4" onSubmit={submit}><label className="block text-sm font-medium">Email<Input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} className="mt-1" /></label><label className="block text-sm font-medium">Password<Input type="password" required minLength={10} autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} className="mt-1" /></label>{error && <p className="rounded-md border border-error/20 bg-error/10 p-3 text-sm text-error" role="alert">{error}</p>}<Button type="submit" loading={busy} className="w-full">{mode === "login" ? "Sign in" : "Register"}</Button></form><button type="button" className="mt-5 text-sm text-accent underline" onClick={onModeChange}>{mode === "login" ? "Create an account" : "Already have an account? Sign in"}</button></Card></main>;
}
