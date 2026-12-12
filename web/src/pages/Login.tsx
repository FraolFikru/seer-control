import { useState } from "react";
import type { FormEvent } from "react";
import type { Session } from "../api";
import { api } from "../api";
import { Alert, Button } from "../components/ui";

/** Sign in, like the pharmacy apps: username + password. For the people who own SEER Pharmacy. */
export default function Login({ onSignedIn }: { onSignedIn: (s: Session) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!username.trim() || !password) return setError("Enter your username and password.");
    setBusy(true);
    setError(null);
    try {
      onSignedIn(await api<Session>("/auth/login", { body: { username: username.trim(), password } }));
    } catch (err) {
      setError((err as Error).message);
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="signin-wrap">
      <form onSubmit={submit} className="panel signin-card" noValidate>
        <div className="brand">
          <img className="brand-logo" src="/logo-light.png" alt="SEER" />
          <img className="brand-logo dark-only" src="/logo-dark.png" alt="SEER" />
          <span className="brand-text"><strong>SEER</strong><small>Control</small></span>
        </div>
        <h1>Sign in</h1>
        <p className="muted-note">For the people who own SEER Pharmacy: create, watch and suspend client pharmacies.</p>
        <label className="signin-field">
          <span>Username</span>
          <input autoFocus autoComplete="username" autoCapitalize="none" spellCheck={false} value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="signin-field">
          <span>Password</span>
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <Alert tone="bad">{error}</Alert>}
        <Button type="submit" variant="primary" size="lg" block disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
      </form>
    </div>
  );
}
