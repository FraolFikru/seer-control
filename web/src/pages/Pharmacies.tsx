import { useCallback, useEffect, useMemo, useState } from "react";
import type { Attention, Overview } from "../api";
import { api } from "../api";
import { go } from "../App";
import { Alert, Badge, Button, Empty, Panel, SearchBox, Stat, Status, Table } from "../components/ui";
import { PLAN_LABEL, ago, birr } from "../format";

const TONE: Record<Attention["level"], "down" | "warn" | "info"> = { bad: "down", warn: "warn", info: "info" };

export function Flags({ items }: { items: Attention[] }) {
  if (!items.length) return <span className="faint">—</span>;
  return (
    <span className="flags">
      {items.map((a, i) => <Badge key={i} tone={TONE[a.level]}>{a.text}</Badge>)}
    </span>
  );
}

/** Every client pharmacy and how it is doing today, with what needs a look. Refreshes every minute. */
export default function Pharmacies() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Overview>("/overview").then((d) => { setData(d); setError(null); }).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 60_000);
    return () => clearInterval(id);
  }, [load]);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase().replace(/-/g, "");
    if (!data || !s) return data?.pharmacies ?? [];
    return data.pharmacies.filter((p) => [p.name, p.code, p.city, p.owner_name, p.owner_phone]
      .some((v) => (v ?? "").toLowerCase().replace(/-/g, "").includes(s)));
  }, [data, q]);

  async function addUnlisted(serverId: number, code: string) {
    setAdding(code);
    try {
      await api("/pharmacies/add-existing", { body: { server_id: serverId, code } });
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setAdding(null);
    }
  }

  if (!data) {
    return error ? <Alert tone="bad">{error}</Alert>
      : <div className="center-note"><span><span className="spinner" />Asking the pharmacy servers… (a sleeping server can take up to a minute)</span></div>;
  }
  const t = data.totals;

  return (
    <>
      {error && <Alert tone="bad">{error}</Alert>}
      <div className="stats">
        <Stat label="Pharmacies" icon="layers" value={<>{t.active}<small>active</small></>} foot={`${t.pharmacies} in all`} />
        <Stat label="Sales today" icon="receipt" tone="up" value={<>{birr(t.today.total)}<small>ETB</small></>} foot={`${t.today.count} sales, all pharmacies`} />
        <Stat label="This month" icon="bars" value={<>{birr(t.month.total)}<small>ETB</small></>} foot={`${t.month.count} sales`} />
        <Stat label="Need a look" icon="warning" tone={t.attention ? "warn" : undefined} value={t.attention} foot="pharmacies with a problem" />
      </div>

      {data.servers.filter((s) => !s.ok).map((s) => (
        <Alert key={s.id} tone="bad">{s.name}: {s.error}</Alert>
      ))}
      {data.servers.length === 0 && (
        <Alert tone="info" action={<Button size="sm" onClick={() => go("#/servers")}>Servers</Button>}>
          No pharmacy server yet. Add one under Servers (or set PHARMACY_SERVER_URL on the controller).
        </Alert>
      )}

      {data.unlisted.length > 0 && (
        <Panel title="On a server, not in the controller yet" icon="info"
          sub="These pharmacies run on one of your servers but aren't listed here, e.g. the first pharmacy. Add them to see and manage them.">
          <Table head={[{ label: "Pharmacy" }, { label: "Code" }, { label: "Server" }, { label: "" }]}>
            {data.unlisted.map((u) => (
              <tr key={`${u.server.id}-${u.code}`}>
                <td>{u.name}</td>
                <td className="mono">{u.display_code}</td>
                <td>{u.server.name}</td>
                <td className="num"><Button size="sm" variant="primary" disabled={adding === u.code} onClick={() => void addUnlisted(u.server.id, u.code)}>{adding === u.code ? "Adding…" : "Add"}</Button></td>
              </tr>
            ))}
          </Table>
        </Panel>
      )}

      <Panel title="Pharmacies" icon="layers" flush
        tools={(
          <div className="actions">
            <SearchBox placeholder="Name, code, city, owner…" value={q} onChange={(e) => setQ(e.target.value)} />
            <Button onClick={() => go("#/existing")}>Add existing</Button>
            <Button variant="primary" icon="plus" onClick={() => go("#/new")}>New pharmacy</Button>
          </div>
        )}>
        {data.pharmacies.length === 0 ? (
          <Empty icon="layers" title="No pharmacies yet">
            Create the first one with <strong>New pharmacy</strong>, or add the pharmacy that already runs with <strong>Add existing</strong>.
          </Empty>
        ) : (
          <Table head={[{ label: "Pharmacy" }, { label: "Status" }, { label: "Plan" }, { label: "Today (ETB)", num: true }, { label: "This month (ETB)", num: true },
            { label: "Last sale" }, { label: "Last sign-in" }, { label: "Needs a look" }]}>
            {shown.map((p) => (
              <tr key={p.code} className="clickable" onClick={() => go(`#/p/${p.code}`)}>
                <td className="cell-name">
                  <strong>{p.name}</strong>
                  <small><span className="code-sm">{p.display_code}</span>{p.city ? ` · ${p.city}` : ""}</small>
                </td>
                <td><Status tone={p.status === "active" ? "success" : "failed"}>{p.status === "active" ? "Active" : "Suspended"}</Status></td>
                <td>{PLAN_LABEL[p.plan] ?? p.plan}</td>
                <td className="num">{p.stats ? <>{birr(p.stats.today.total)} <span className="faint">· {p.stats.today.count}</span></> : "—"}</td>
                <td className="num">{p.stats ? birr(p.stats.month.total) : "—"}</td>
                <td className="nowrap">{p.stats ? ago(p.stats.last_sale_at) : "—"}</td>
                <td className="nowrap">{p.stats ? ago(p.stats.last_sign_in_at) : "—"}</td>
                <td><Flags items={p.attention} /></td>
              </tr>
            ))}
            {shown.length === 0 && <tr><td colSpan={8} className="muted">No pharmacy matches "{q}".</td></tr>}
          </Table>
        )}
      </Panel>
    </>
  );
}
