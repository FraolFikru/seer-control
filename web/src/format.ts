// Money is santim (100 = 1 ETB), as everywhere in SEER Pharmacy. Times are shown in Addis Ababa.

export const birr = (santim: number) =>
  (santim / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** "3 min ago", "5 h ago", "yesterday", "12 days ago", "never". */
export function ago(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return d === 1 ? "yesterday" : `${d} days ago`;
}

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Addis_Ababa",
  });

export const bytes = (n: number | null | undefined) =>
  n == null ? "—" : n < 1_000_000 ? `${Math.max(1, Math.round(n / 1000))} KB` : `${(n / 1_000_000).toFixed(1)} MB`;

export const PLAN_LABEL: Record<string, string> = { trial: "Trial", paid: "Paid", free: "Free" };

/** What an audit entry says, in words. */
export function actionLabel(action: string): string {
  return ({
    "pharmacy.create": "Created the pharmacy",
    "pharmacy.add_existing": "Added an existing pharmacy",
    "pharmacy.update": "Changed details",
    "pharmacy.suspend": "Suspended",
    "pharmacy.reactivate": "Reactivated",
    "pharmacy.owner_password": "New owner password",
    "server.add": "Added a server",
    "server.update": "Changed a server",
    "admin.add": "Added an admin",
    "admin.on": "Turned an admin on",
    "admin.off": "Turned an admin off",
    "admin.password": "Changed own password",
  } as Record<string, string>)[action] ?? action;
}

export async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}
