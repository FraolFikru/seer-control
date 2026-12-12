import { useCallback, useEffect, useState } from "react";
import type { Pharmacy } from "../api";
import { api } from "../api";
import { go } from "../App";
import { Icon } from "../components/Icon";
import { Alert, Button, Field, IconButton, Input, Panel, Select, Stat, Status } from "../components/ui";
import { PLAN_LABEL, actionLabel, ago, birr, bytes, copy, dateTime } from "../format";
import { Flags } from "./Pharmacies";

/** One client pharmacy: how it is doing, how to connect its PCs, its details, and what you can do. */
export default function PharmacyPage({ code }: { code: string }) {
  const [p, setP] = useState<Pharmacy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(() => {
    api<{ pharmacy: Pharmacy }>(`/pharmacies/${encodeURIComponent(code)}`)
      .then((d) => { setP(d.pharmacy); setError(null); })
      .catch((e: Error) => setError(e.message));
  }, [code]);
  useEffect(load, [load]);

  if (!p) {
    return error ? <Alert tone="bad" action={<Button size="sm" onClick={() => go("#/")}>Back</Button>}>{error}</Alert>
      : <div className="center-note"><span><span className="spinner" />Asking its server…</span></div>;
  }
  const s = p.stats;

  return (
    <>
      <div className="row wrap no-print">
        <Button variant="ghost" icon="arrow-down-left" onClick={() => go("#/")}>All pharmacies</Button>
      </div>
      {error && <Alert tone="bad">{error}</Alert>}
      {note && <Alert tone="ok">{note}</Alert>}

      <Panel>
        <div className="panel-body stack tight" style={{ paddingTop: 16 }}>
          <div className="row wrap" style={{ justifyContent: "space-between", gap: 16 }}>
            <div className="stack tight">
              <h2 style={{ margin: 0 }}>{p.name}</h2>
              <div className="row wrap">
                <Status tone={p.status === "active" ? "success" : "failed"}>{p.status === "active" ? "Active" : "Suspended"}</Status>
                <span className="muted">{PLAN_LABEL[p.plan]} · {p.server?.name ?? "no server"} · since {dateTime(p.created_at)}</span>
              </div>
            </div>
            <CodeBox code={p.display_code} />
          </div>
          {p.attention.length > 0 && <Flags items={p.attention} />}
        </div>
      </Panel>

      {s ? (
        <div className="stats">
          <Stat label="Sales today" icon="receipt" tone="up" value={<>{birr(s.today.total)}<small>ETB</small></>} foot={`${s.today.count} sales`} />
          <Stat label="This month" icon="bars" value={<>{birr(s.month.total)}<small>ETB</small></>} foot={`${s.month.count} sales`} />
          <Stat label="Last sale" icon="clock" value={ago(s.last_sale_at)} foot={s.last_sale_at ? dateTime(s.last_sale_at) : "no sales yet"} />
          <Stat label="Last sign-in" icon="user" value={ago(s.last_sign_in_at)} foot={`${s.owners} owner · ${s.staff} staff logins`} />
        </div>
      ) : (
        <Alert tone="bad">{p.error ?? "No numbers from its server."}</Alert>
      )}

      <div className="page-grid">
        {s && (
          <Panel title="Health" icon="shield" sub="Totals only: no single sales, customers or patients leave the pharmacy.">
            <dl className="kv health">
              <dt>Offline sales today</dt><dd>{s.offline_sales_today}</dd>
              <dt>Offline sales refused (7 days)</dt><dd className={s.refused_offline_sales_7d ? "neg" : undefined}>{s.refused_offline_sales_7d}</dd>
              <dt>Open stock alerts</dt><dd>{s.open_alerts}</dd>
              <dt>Fridge last logged</dt><dd>{ago(s.last_temperature_at)}</dd>
              <dt>Products</dt><dd>{s.products}</dd>
              <dt>Database size</dt><dd>{bytes(s.database_bytes)}</dd>
            </dl>
          </Panel>
        )}
        <Connect p={p} />
      </div>

      <div className="page-grid">
        <Details p={p} onSaved={(np, msg) => { setP({ ...p, ...np }); setNote(msg); }} onError={setError} />
        <div className="stack">
          <OwnerPassword code={p.code} onError={setError} />
          <SuspendBox p={p} onDone={(np, msg) => { setP({ ...p, ...np }); setNote(msg); load(); }} onError={setError} />
        </div>
      </div>

      {p.activity && p.activity.length > 0 && (
        <Panel title="Activity" icon="clock">
          <ul className="activity">
            {p.activity.map((a, i) => (
              <li key={i}><time>{dateTime(a.created_at)}</time><span>{actionLabel(a.action)}{a.by_name ? ` — ${a.by_name}` : ""}</span></li>
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}

function CodeBox({ code }: { code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="code-big" title="Pharmacy code: what its staff type on a new PC">
      {code}
      <IconButton icon={copied ? "check" : "copy"} label="Copy the code" onClick={() => void copy(code).then(setCopied)} />
    </span>
  );
}

function Connect({ p }: { p: Pharmacy }) {
  return (
    <Panel title="Connect a PC or website" icon="sparkles">
      <div className="handover">
        <ol>
          <li>Install <strong>SEER Pharmacy</strong> on the PC (the desktop app).</li>
          <li>On its first screen, type the pharmacy code <strong className="mono">{p.display_code}</strong>.</li>
          <li>Sign in with the owner's username and password, then add the staff in Owner → Settings → Team logins.</li>
        </ol>
        {p.api_url && (
          <p className="fine-print" style={{ margin: 0 }}>
            Server address, for a PC or site set up by hand: <span className="mono">{p.api_url}</span>
          </p>
        )}
      </div>
    </Panel>
  );
}

function Details({ p, onSaved, onError }: { p: Pharmacy; onSaved: (p: Pharmacy, msg: string) => void; onError: (m: string) => void }) {
  const [f, setF] = useState({ name: p.name, owner_name: p.owner_name ?? "", owner_phone: p.owner_phone ?? "", city: p.city ?? "",
    plan: p.plan, notes: p.notes ?? "" });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function save() {
    setBusy(true);
    try {
      const r = await api<{ pharmacy: Pharmacy }>(`/pharmacies/${p.code}`, { method: "PATCH", body: f });
      onSaved(r.pharmacy, "Details saved.");
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Details" icon="pencil">
      <div className="panel-body stack tight">
        <div className="form-grid">
          <Field label="Pharmacy name" className="span-2"><Input value={f.name} onChange={set("name")} /></Field>
          <Field label="Owner"><Input value={f.owner_name} onChange={set("owner_name")} /></Field>
          <Field label="Owner's phone"><Input value={f.owner_phone} onChange={set("owner_phone")} inputMode="tel" /></Field>
          <Field label="City"><Input value={f.city} onChange={set("city")} /></Field>
          <Field label="Plan">
            <Select value={f.plan} onChange={set("plan")}>
              <option value="trial">Trial</option><option value="paid">Paid</option><option value="free">Free</option>
            </Select>
          </Field>
        </div>
        <Field label="Notes"><textarea className="textarea" value={f.notes} onChange={set("notes")} maxLength={500} /></Field>
        <div className="actions"><Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? "Saving…" : "Save details"}</Button></div>
      </div>
    </Panel>
  );
}

function OwnerPassword({ code, onError }: { code: string; onError: (m: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState<{ username: string; password: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function reset() {
    setBusy(true);
    try {
      setDone(await api<{ username: string; password: string }>(`/pharmacies/${code}/owner-password`, { body: { username, password } }));
      setPassword("");
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Owner can't sign in?" icon="user" sub="Gives the owner a new password or PIN and unlocks the login.">
      <div className="panel-body stack tight">
        <div className="form-grid">
          <Field label="Owner's username" hint="Empty: the pharmacy's owner"><Input value={username} onChange={(e) => setUsername(e.target.value)} autoCapitalize="none" /></Field>
          <Field label="New password or PIN" hint="Empty: one is made up"><Input value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" /></Field>
        </div>
        {done && (
          <Alert tone="ok" icon="check">
            <span>New sign-in for <strong>{done.username}</strong>: <span className="secret">{done.password}</span> Tell the owner; it isn't shown again.</span>
          </Alert>
        )}
        <div className="actions"><Button disabled={busy} onClick={() => void reset()}>{busy ? "Setting…" : "Set a new password"}</Button></div>
      </div>
    </Panel>
  );
}

function SuspendBox({ p, onDone, onError }: { p: Pharmacy; onDone: (p: Pharmacy, msg: string) => void; onError: (m: string) => void }) {
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const suspended = p.status === "suspended";

  useEffect(() => {
    if (!sure) return;
    const id = setTimeout(() => setSure(false), 6000);
    return () => clearTimeout(id);
  }, [sure]);

  async function act() {
    if (!suspended && !sure) return setSure(true);
    setBusy(true);
    try {
      const r = await api<{ pharmacy: Pharmacy }>(`/pharmacies/${p.code}/${suspended ? "reactivate" : "suspend"}`, { method: "POST" });
      onDone(r.pharmacy, suspended ? "Reactivated: the pharmacy can sign in and sell again." : "Suspended: the pharmacy's apps are refused until you reactivate it.");
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
      setSure(false);
    }
  }

  return (
    <Panel title={suspended ? "Suspended" : "Suspend"} icon="warning"
      sub={suspended ? "Its apps are refused. Its data is kept; reactivating brings everything back."
        : "Stops its apps (e.g. unpaid). Its data is kept, and reactivating brings it back."}>
      <div className="panel-body actions">
        <Button variant={suspended ? "primary" : "danger"} disabled={busy} onClick={() => void act()}>
          {suspended ? (busy ? "Reactivating…" : "Reactivate") : busy ? "Suspending…" : sure ? "Click again to suspend" : "Suspend pharmacy"}
        </Button>
        {sure && <span className="muted row"><Icon name="info" /> Its counter stops within a few seconds.</span>}
      </div>
    </Panel>
  );
}
