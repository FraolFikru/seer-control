// Talking to the controller's own API (/api on the same address). Admins sign in with a
// username + password; the bearer token is kept in this browser (localStorage "sc.session").

export interface Admin { id: number; username: string; full_name: string; active: boolean; created_at: string }
export interface Session { token: string; admin: Admin }

export interface Stats {
  today: { count: number; total: number };
  month: { count: number; total: number };
  last_sale_at: string | null;
  last_sign_in_at: string | null;
  last_temperature_at: string | null;
  offline_sales_today: number;
  refused_offline_sales_7d: number;
  open_alerts: number;
  products: number;
  owners: number;
  staff: number;
  database_bytes: number | null;
}
export interface Attention { level: "bad" | "warn" | "info"; text: string }
export interface Pharmacy {
  code: string; display_code: string; name: string; status: "active" | "suspended"; plan: "trial" | "paid" | "free";
  owner_name: string | null; owner_phone: string | null; city: string | null; notes: string | null; created_at: string;
  server: { id: number; name: string } | null; api_url: string | null;
  stats: Stats | null; error: string | null; attention: Attention[];
  activity?: Activity[];
}
export interface Server {
  id: number; name: string; url: string; token_env: string; key_set: boolean; created_at: string;
  pharmacies?: number; ok?: boolean; error?: string; on_server?: number;
}
export interface Unlisted { code: string; display_code: string; name: string; status: string; server: { id: number; name: string } }
export interface Overview {
  totals: { pharmacies: number; active: number; today: { count: number; total: number }; month: { count: number; total: number }; attention: number };
  pharmacies: Pharmacy[];
  unlisted: Unlisted[];
  servers: Server[];
}
export interface Activity { created_at: string; action: string; code?: string | null; details: string | null; by_name: string | null }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

const SESSION_KEY = "sc.session";

export function loadSession(): Session | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

export function saveSession(s: Session | null) {
  try {
    if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s));
    else localStorage.removeItem(SESSION_KEY);
  } catch {
    /* private mode: the session lives in memory only */
  }
}

let onUnauthorized: (() => void) | null = null;
export const setUnauthorizedHandler = (fn: () => void) => (onUnauthorized = fn);

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const session = loadSession();
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: opts.method ?? (opts.body !== undefined ? "POST" : "GET"),
      headers: {
        ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(session ? { Authorization: `Bearer ${session.token}` } : {}),
      },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "network", "Can't reach the controller. Check the internet connection.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string } }).error ?? {};
    if (res.status === 401 && path !== "/auth/login") onUnauthorized?.();
    throw new ApiError(res.status, err.code ?? "error", err.message ?? `Request failed (${res.status})`);
  }
  return data as T;
}
