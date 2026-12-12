import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type { Pharmacy, Server } from "../api";
import { api } from "../api";
import { go } from "../App";
import { Alert, Button, Field, Input, Panel, Select } from "../components/ui";

type Form = Record<"name" | "city" | "owner_name" | "owner_phone" | "owner_username" | "owner_password" | "plan" | "notes" | "code" | "server_id", string>;
const EMPTY: Form = { name: "", city: "", owner_name: "", owner_phone: "", owner_username: "", owner_password: "", plan: "trial", notes: "", code: "", server_id: "" };

/** A username from the owner's name: "Abebe Kebede" -> "abebe". */
const suggestUsername = (name: string) => name.trim().split(/\s+/)[0]?.toLowerCase().replace(/[^a-z0-9._-]/g, "") ?? "";

function useServers() {
  const [servers, setServers] = useState<Server[]>([]);
  useEffect(() => { api<{ servers: Server[] }>("/servers").then((d) => setServers(d.servers)).catch(() => undefined); }, []);
  return servers;
}

/** Create a client pharmacy: its own database and owner login on a server, and its code for the PCs. */
export function NewPharmacy() {
  const servers = useServers();
  const [f, setF] = useState<Form>(EMPTY);
  const [touchedUser, setTouchedUser] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [made, setMade] = useState<{ pharmacy: Pharmacy; owner: { username: string; password: string } } | null>(null);
  const set = (k: keyof Form) => (e: { target: { value: string } }) => {
    const v = e.target.value;
    setF((old) => ({ ...old, [k]: v, ...(k === "owner_name" && !touchedUser ? { owner_username: suggestUsername(v) } : {}) }));
    if (k === "owner_username") setTouchedUser(true);
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.name.trim() || !f.owner_name.trim() || !f.owner_username.trim()) return setError("Fill in the pharmacy's name, the owner and a username.");
    setBusy(true);
    setError(null);
    try {
      const body = { ...f, server_id: f.server_id || undefined, code: f.code || undefined };
      setMade(await api("/pharmacies", { body }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (made) return <Handover made={made} onAnother={() => { setMade(null); setF(EMPTY); setTouchedUser(false); }} />;

  return (
    <form onSubmit={submit} className="stack" noValidate>
      <p className="page-intro">The pharmacy gets its own database (with the starter product list), its owner's login, and a code its staff type on each PC.</p>
      {error && <Alert tone="bad">{error}</Alert>}
      <div className="page-grid">
        <Panel title="Pharmacy" icon="layers">
          <div className="panel-body form-grid">
            <Field label="Name" className="span-2"><Input autoFocus value={f.name} onChange={set("name")} placeholder="Abebe Pharmacy" maxLength={120} /></Field>
            <Field label="City"><Input value={f.city} onChange={set("city")} placeholder="Addis Ababa" /></Field>
            <Field label="Plan">
              <Select value={f.plan} onChange={set("plan")}>
                <option value="trial">Trial</option><option value="paid">Paid</option><option value="free">Free</option>
              </Select>
            </Field>
            {servers.length > 1 && (
              <Field label="Server" className="span-2">
                <Select value={f.server_id} onChange={set("server_id")}>
                  {servers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
              </Field>
            )}
            <Field label="Notes" className="span-2"><textarea className="textarea" value={f.notes} onChange={set("notes")} maxLength={500} /></Field>
          </div>
        </Panel>
        <Panel title="Owner" icon="user">
          <div className="panel-body form-grid">
            <Field label="Full name" className="span-2"><Input value={f.owner_name} onChange={set("owner_name")} placeholder="Abebe Kebede" /></Field>
            <Field label="Phone"><Input value={f.owner_phone} onChange={set("owner_phone")} inputMode="tel" placeholder="+251 9…" /></Field>
            <Field label="Username" hint="What the owner signs in with"><Input value={f.owner_username} onChange={set("owner_username")} autoCapitalize="none" spellCheck={false} /></Field>
            <Field label="Password or PIN" hint="Empty: one is made up and shown once" className="span-2">
              <Input value={f.owner_password} onChange={set("owner_password")} autoComplete="off" />
            </Field>
            <Field label="Pharmacy code" hint="Empty: a new one like 7K2Q-9XMD" className="span-2">
              <Input value={f.code} onChange={set("code")} autoCapitalize="characters" spellCheck={false} />
            </Field>
          </div>
        </Panel>
      </div>
      <div className="actions">
        <Button type="submit" variant="primary" icon="plus" disabled={busy}>{busy ? "Creating… (a sleeping server can take a minute)" : "Create pharmacy"}</Button>
        <Button type="button" variant="ghost" onClick={() => go("#/")}>Cancel</Button>
      </div>
    </form>
  );
}

/** What to give the owner: shown once, printable. */
function Handover({ made, onAnother }: { made: { pharmacy: Pharmacy; owner: { username: string; password: string } }; onAnother: () => void }) {
  const p = made.pharmacy;
  return (
    <div className="stack">
      <Alert tone="ok">{p.name} is ready. Give the owner the details below: the password isn't shown again.</Alert>
      <Panel title={`SEER Pharmacy · ${p.name}`} icon="sparkles">
        <div className="handover">
          <dl className="kv pairs">
            <dt>Pharmacy code</dt><dd><span className="code-big">{p.display_code}</span></dd>
            <dt>Owner's username</dt><dd><span className="secret">{made.owner.username}</span></dd>
            <dt>Password</dt><dd><span className="secret">{made.owner.password}</span></dd>
          </dl>
          <ol>
            <li>Install SEER Pharmacy on each PC in the shop.</li>
            <li>On its first screen, type the pharmacy code <strong className="mono">{p.display_code}</strong>.</li>
            <li>Sign in as <strong>{made.owner.username}</strong>, then change the password and add the staff in Owner → Settings → Team logins.</li>
          </ol>
        </div>
      </Panel>
      <div className="actions no-print">
        <Button icon="file" onClick={() => window.print()}>Print</Button>
        <Button variant="primary" onClick={() => go(`#/p/${p.code}`)}>Open {p.name}</Button>
        <Button variant="ghost" onClick={onAnother}>Create another</Button>
      </div>
    </div>
  );
}

/** A pharmacy that already has its database on a server (the first pharmacy): add it to the controller. */
export function AddExisting() {
  const servers = useServers();
  const [f, setF] = useState({ server_id: "", code: "", name: "", db_url_env: "DATABASE_URL", owner_name: "", owner_phone: "", city: "", plan: "paid" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ pharmacy: Pharmacy }>("/pharmacies/add-existing", {
        body: { ...f, server_id: f.server_id || undefined, code: f.code || undefined, name: f.name || undefined },
      });
      go(`#/p/${r.pharmacy.code}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="stack" noValidate>
      <p className="page-intro">
        For a pharmacy whose database is already on the server, like the first pharmacy (its server lists it at start when
        DEFAULT_PHARMACY is set). Nothing in the pharmacy changes.
      </p>
      {error && <Alert tone="bad">{error}</Alert>}
      <Panel title="Pharmacy" icon="layers">
        <div className="panel-body form-grid">
          <Field label="Pharmacy code" hint="The code it has on the server, e.g. BETEL-0001 (empty: a new one)">
            <Input autoFocus value={f.code} onChange={set("code")} autoCapitalize="characters" spellCheck={false} />
          </Field>
          <Field label="Name" hint="Empty: the name in its settings"><Input value={f.name} onChange={set("name")} /></Field>
          <Field label="Server setting with its database" hint="On the pharmacy server: usually DATABASE_URL">
            <Input value={f.db_url_env} onChange={set("db_url_env")} autoCapitalize="characters" spellCheck={false} />
          </Field>
          {servers.length > 1 && (
            <Field label="Server">
              <Select value={f.server_id} onChange={set("server_id")}>
                {servers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </Select>
            </Field>
          )}
          <Field label="Owner"><Input value={f.owner_name} onChange={set("owner_name")} /></Field>
          <Field label="Owner's phone"><Input value={f.owner_phone} onChange={set("owner_phone")} inputMode="tel" /></Field>
          <Field label="City"><Input value={f.city} onChange={set("city")} /></Field>
          <Field label="Plan">
            <Select value={f.plan} onChange={set("plan")}>
              <option value="trial">Trial</option><option value="paid">Paid</option><option value="free">Free</option>
            </Select>
          </Field>
        </div>
      </Panel>
      <div className="actions">
        <Button type="submit" variant="primary" disabled={busy}>{busy ? "Adding…" : "Add pharmacy"}</Button>
        <Button type="button" variant="ghost" onClick={() => go("#/")}>Cancel</Button>
      </div>
    </form>
  );
}
