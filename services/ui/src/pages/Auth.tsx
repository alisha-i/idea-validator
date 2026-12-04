import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { Brand, ErrorNote, ThemeToggle } from "../components/Shell";
import { useAuth } from "../lib/auth";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { login, register } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "login") { await login(email, password); nav("/validate"); }
      else { await register(email, password, name); nav("/profile?welcome=1"); }
    } catch (err) {
      const a = err as ApiError;
      setError(a.code === "validation_error" ? "Check the form: the email must be valid and the password at least 8 characters." : a.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid-bg flex min-h-screen flex-col">
      <header className="flex items-center justify-between px-5 py-5"><Brand /><ThemeToggle /></header>
      <div className="grid flex-1 place-items-center px-5 pb-16">
        <div className="panel w-full max-w-sm overflow-hidden shadow-[0_40px_80px_-50px_rgb(var(--signal)/0.55)]">
          <div className="border-b border-line bg-raised/50 px-6 py-2.5 font-mono text-xs text-muted">
            <span className="text-go">❯</span> gonogo {mode === "login" ? "login" : "init"}
          </div>
          <div className="p-6">
            <h1 className="text-2xl">{mode === "login" ? "Log in" : "Create your account"}</h1>
            <p className="mt-1 text-sm text-muted">
              {mode === "login" ? "Pick up where you left off." : "Next, you'll tell us your skills and hours so verdicts fit you."}
            </p>
            <form className="mt-6 space-y-4" onSubmit={submit} noValidate>
              {mode === "register" && (
                <div><label className="label" htmlFor="name">name</label>
                  <input id="name" className="field" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} /></div>
              )}
              <div><label className="label" htmlFor="email">email</label>
                <input id="email" type="email" required className="field" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} /></div>
              <div><label className="label" htmlFor="password">password</label>
                <input id="password" type="password" required minLength={8} className="field" autoComplete={mode === "login" ? "current-password" : "new-password"}
                       value={password} onChange={(e) => setPassword(e.target.value)} aria-describedby="pw-hint" />
                {mode === "register" && <p id="pw-hint" className="hint mt-1">At least 8 characters.</p>}</div>
              <ErrorNote message={error} />
              <button className="btn-primary w-full py-2.5" disabled={busy}>{busy ? "One moment…" : mode === "login" ? "Log in" : "Create account"}</button>
            </form>
            <p className="mt-6 text-sm text-muted">
              {mode === "login" ? <>No account yet? <Link className="btn-link" to="/register">Create one</Link></>
                                : <>Already registered? <Link className="btn-link" to="/login">Log in</Link></>}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
