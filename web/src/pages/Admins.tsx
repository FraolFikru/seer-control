import { useCallback, useEffect, useState } from "react";
import type { Admin, Session } from "../api";
import { api } from "../api";
import { Alert, Button, Field, Input, Panel, Status, Table } from "../components/ui";
import { dateTime } from "../format";

/** The people who own SEER Pharmacy and may use this controller. */
export default function Admins({ me, onSession }: { me: Admin; onSession: (s: Session) => void }) {
  const [admins, setAdmins] = useState<Admin[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [f, setF] = useState({ username: "", full_name: "", password: "" });
  const [pw, setPw] = useState({ current: "", new: "" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api<{ admins: Admin[] }>("/admins").then((d) => setAdmins(d.admins)).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function run(fn: () => Promise<string>) {
    setBusy(true);
    setError(null);
    try {
      setNote(await fn());
      load();
    } catch (e) {
      setError((e as Error).message);
      setNote(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error && <Alert tone="bad">{error}</Alert>}
      {note && <Alert tone="ok">{note}</Alert>}
      <Panel title="Admins" icon="users" flush>
        <Table head={[{ label: "Name" }, { label: "Username" }, { label: "Since" }, { label: "" }, { label: "" }]}>
          {admins.map((a) => (
            <tr key={a.id}>
              <td>{a.full_name}{a.id === me.id && <span className="faint"> (you)</span>}</td>
              <td className="mono">{a.username}</td>
              <td className="nowrap">{dateTime(a.created_at)}</td>
              <td><Status tone={a.active ? "success" : "neutral"}>{a.active ? "Active" : "Off"}</Status></td>
              <td className="num">
                {a.id !== me.id && (
                  <Button size="sm" variant={a.active ? "ghost" : "default"} disabled={busy}
                    onClick={() => void run(async () => {
                      await api(`/admins/${a.id}`, { method: "PATCH", body: { active: !a.active } });
                      return a.active ? `${a.full_name} can't sign in any more.` : `${a.full_name} can sign in again.`;
                    })}>
                    {a.active ? "Turn off" : "Turn on"}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Panel>

      <div className="page-grid">
        <Panel title="Add an admin" icon="plus" sub="Someone else who owns SEER Pharmacy with you.">
          <div className="panel-body stack tight">
            <div className="form-grid">
              <Field label="Full name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
              <Field label="Username"><Input value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} autoCapitalize="none" /></Field>
              <Field label="Password" hint="At least 10 characters" className="span-2">
                <Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" />
              </Field>
            </div>
            <div className="actions">
              <Button disabled={busy} onClick={() => void run(async () => {
                await api("/admins", { body: f });
                setF({ username: "", full_name: "", password: "" });
                return `${f.full_name || f.username} added.`;
              })}>Add admin</Button>
            </div>
          </div>
        </Panel>

        <Panel title="Your password" icon="shield">
          <div className="panel-body stack tight">
            <div className="form-grid">
              <Field label="Current password"><Input type="password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} autoComplete="current-password" /></Field>
              <Field label="New password" hint="At least 10 characters"><Input type="password" value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} autoComplete="new-password" /></Field>
            </div>
            <div className="actions">
              <Button disabled={busy || !pw.current || !pw.new} onClick={() => void run(async () => {
                onSession(await api<Session>("/auth/password", { body: pw }));
                setPw({ current: "", new: "" });
                return "Password changed. Your other sign-ins were signed out.";
              })}>Change password</Button>
            </div>
          </div>
        </Panel>
      </div>
    </>
  );
}
