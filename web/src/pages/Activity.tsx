import { useEffect, useState } from "react";
import type { Activity as Entry } from "../api";
import { api } from "../api";
import { Alert, Empty, Panel, Table } from "../components/ui";
import { actionLabel, dateTime } from "../format";

/** Who did what in the controller, newest first. */
export default function Activity() {
  const [rows, setRows] = useState<Entry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ activity: Entry[] }>("/activity").then((d) => setRows(d.activity)).catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <Alert tone="bad">{error}</Alert>;
  if (!rows) return <div className="center-note"><span><span className="spinner" />Loading…</span></div>;
  return (
    <Panel title="Activity" icon="clock" flush>
      {rows.length === 0 ? <Empty icon="clock" title="Nothing yet" /> : (
        <Table head={[{ label: "When" }, { label: "Who" }, { label: "What" }, { label: "Pharmacy" }]}>
          {rows.map((r, i) => (
            <tr key={i}>
              <td className="nowrap">{dateTime(r.created_at)}</td>
              <td>{r.by_name ?? "—"}</td>
              <td>{actionLabel(r.action)}</td>
              <td>{r.code ? <a className="mono" href={`#/p/${r.code}`}>{r.code}</a> : <span className="faint">—</span>}</td>
            </tr>
          ))}
        </Table>
      )}
    </Panel>
  );
}
