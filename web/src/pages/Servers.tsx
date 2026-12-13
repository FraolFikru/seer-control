import { useCallback, useEffect, useState } from "react";
import type { Server } from "../api";
import { api } from "../api";
import { Alert, Button, Field, Input, Panel, Status } from "../components/ui";

/** The pharmacy servers (Pharmacy-Management's API in "many pharmacies" mode) this controller uses. */
export default function Servers() {
  const [servers, setServers] = useState<Server[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(() => {
    api<{ servers: Server[] }>("/servers").then((d) => setServers(d.servers)).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  return (
    <>
      <p className="page-intro">
        A server runs many pharmacies, each with its own database. The controller reaches it with its key: the server's
        CONTROL_TOKEN, set on this controller under the name shown (never stored in the controller's database).
      </p>
      {error && <Alert tone="bad">{error}</Alert>}
      {note && <Alert tone="ok">{note}</Alert>}
      {!servers ? <div className="center-note"><span><span className="spinner" />Checking the servers…</span></div> : (
        servers.map((s) => <ServerCard key={s.id} s={s} onSaved={(m) => { setNote(m); load(); }} onError={setError} />)
      )}
      <AddServer onAdded={(m) => { setNote(m); load(); }} onError={setError} />
    </>
  );
}

function ServerCard({ s, onSaved, onError }: { s: Server; onSaved: (m: string) => void; onError: (m: string) => void }) {
  const [name, setName] = useState(s.name);
  const [url, setUrl] = useState(s.url);
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await api(`/servers/${s.id}`, { method: "PATCH", body: { name, url } });
      onSaved(url !== s.url ? `${name} moved: its pharmacies' PCs follow it the next time they start.` : "Saved.");
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title={s.name} icon="chip"
      tools={s.ok ? <Status tone="success">Reachable · {s.on_server} pharmacies</Status> : <Status tone="failed">Not reachable</Status>}>
      <div className="panel-body stack tight">
        {!s.ok && s.error && <Alert tone="bad">{s.error}</Alert>}
        {!s.key_set && <Alert tone="warn">Its key is missing: set {s.token_env} on the controller's host.</Alert>}
        <div className="form-grid">
          <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Address" hint="After a move, put its new address here" className="span-2"><Input value={url} onChange={(e) => setUrl(e.target.value)} spellCheck={false} /></Field>
          <Field label="Key setting"><Input value={s.token_env} disabled /></Field>
        </div>
        <div className="actions"><Button disabled={busy || (name === s.name && url === s.url)} onClick={() => void save()}>{busy ? "Checking…" : "Save"}</Button></div>
      </div>
    </Panel>
  );
}

function AddServer({ onAdded, onError }: { onAdded: (m: string) => void; onError: (m: string) => void }) {
  const [f, setF] = useState({ name: "", url: "", token_env: "" });
  const [busy, setBusy] = useState(false);

  async function add() {
    setBusy(true);
    try {
      await api("/servers", { body: f });
      setF({ name: "", url: "", token_env: "" });
      onAdded(`${f.name || "The server"} added.`);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Add a server" icon="plus" sub="For a second server, or a big client's own one. Set its key on this controller first.">
      <div className="panel-body stack tight">
        <div className="form-grid">
          <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Second server" /></Field>
          <Field label="Address" className="span-2"><Input value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="https://pharmacy-api-2.example.et" spellCheck={false} /></Field>
          <Field label="Key setting" hint="e.g. SERVER2_TOKEN"><Input value={f.token_env} onChange={(e) => setF({ ...f, token_env: e.target.value.toUpperCase() })} spellCheck={false} /></Field>
        </div>
        <div className="actions"><Button disabled={busy || !f.url || !f.token_env} onClick={() => void add()}>{busy ? "Checking…" : "Add server"}</Button></div>
      </div>
    </Panel>
  );
}
