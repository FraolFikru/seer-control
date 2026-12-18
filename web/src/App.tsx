import { useCallback, useEffect, useState } from "react";
import type { Session } from "./api";
import { api, loadSession, saveSession, setUnauthorizedHandler } from "./api";
import { Icon } from "./components/Icon";
import { cx } from "./components/ui";
import Activity from "./pages/Activity";
import Admins from "./pages/Admins";
import Login from "./pages/Login";
import { AddExisting, NewPharmacy } from "./pages/NewPharmacy";
import PharmacyPage from "./pages/Pharmacy";
import Pharmacies from "./pages/Pharmacies";
import Servers from "./pages/Servers";

// Pages live in the address after "#", as in the pharmacy apps: #/, #/new, #/p/7K2Q9XMD …
type Route =
  | { page: "pharmacies" } | { page: "new" } | { page: "existing" } | { page: "pharmacy"; code: string }
  | { page: "servers" } | { page: "admins" } | { page: "activity" };

function routeFromHash(): Route {
  const h = window.location.hash.replace(/^#\/?/, "");
  if (h.startsWith("p/")) return { page: "pharmacy", code: decodeURIComponent(h.slice(2)) };
  if (h === "new" || h === "existing" || h === "servers" || h === "admins" || h === "activity") return { page: h };
  return { page: "pharmacies" };
}

export const go = (path: string) => { window.location.hash = path; window.scrollTo({ top: 0 }); };

const NAV: { page: Route["page"]; path: string; label: string; icon: string }[] = [
  { page: "pharmacies", path: "#/", label: "Pharmacies", icon: "layers" },
  { page: "new", path: "#/new", label: "New pharmacy", icon: "plus" },
  { page: "servers", path: "#/servers", label: "Servers", icon: "chip" },
  { page: "admins", path: "#/admins", label: "Admins", icon: "users" },
  { page: "activity", path: "#/activity", label: "Activity", icon: "clock" },
];

const TITLES: Record<Route["page"], string> = {
  pharmacies: "Pharmacies", new: "New pharmacy", existing: "Add an existing pharmacy", pharmacy: "Pharmacy",
  servers: "Servers", admins: "Admins", activity: "Activity",
};

type Theme = "dark" | "light";
const THEME_KEY = "sc.theme";

export default function App() {
  const [session, setSession] = useState<Session | null>(() => loadSession());
  const [route, setRoute] = useState<Route>(routeFromHash);
  const [navOpen, setNavOpen] = useState(false);
  const [fresh, setFresh] = useState(0); // clicking the page you're on starts it fresh (e.g. a new "New pharmacy" form)
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark"));

  const signOut = useCallback(() => {
    void api("/auth/logout", { method: "POST" }).catch(() => undefined);
    saveSession(null);
    setSession(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => { saveSession(null); setSession(null); });
    const onHash = () => { setRoute(routeFromHash()); setNavOpen(false); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(THEME_KEY, theme); } catch { /* ignore */ }
  }, [theme]);

  useEffect(() => {
    document.body.classList.toggle("nav-open", navOpen);
  }, [navOpen]);

  useEffect(() => {
    document.title = `SEER Control · ${TITLES[route.page]}`;
  }, [route.page]);

  if (!session) return <Login onSignedIn={(s) => { saveSession(s); setSession(s); }} />;

  const initials = session.admin.full_name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  const current = route.page === "pharmacy" || route.page === "existing" ? "pharmacies" : route.page;

  return (
    <div className="layout">
      <aside className="sidebar" aria-label="Main menu">
        <div className="brand">
          <img className="brand-logo" src="/logo-light.png" alt="" />
          <img className="brand-logo dark-only" src="/logo-dark.png" alt="" />
          <span className="brand-text"><strong>SEER</strong><small>Control</small></span>
        </div>
        <div className="profile">
          <span className="avatar">{initials}</span>
          <span className="profile-text"><strong>{session.admin.full_name}</strong><small>SEER Pharmacy owner</small></span>
        </div>
        <p className="nav-heading">Main menu</p>
        <nav className="nav">
          {NAV.map((n) => (
            <a key={n.page} href={n.path} className={cx(current === n.page && "active")} aria-current={current === n.page ? "page" : undefined}
              onClick={() => { if (route.page === n.page) setFresh((x) => x + 1); setNavOpen(false); }}>
              <Icon name={n.icon} />{n.label}
            </a>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <nav className="nav">
            <a onClick={signOut} role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && signOut()}>
              <Icon name="logout" />Sign out
            </a>
          </nav>
        </div>
      </aside>
      <div className="scrim" onClick={() => setNavOpen(false)} />

      <main className="main">
        <header className="topbar">
          <button className="icon-btn menu-btn" aria-label="Menu" onClick={() => setNavOpen((o) => !o)}><Icon name="menu" /></button>
          <h1>{TITLES[route.page]}</h1>
          <div className="topbar-right">
            <div className="seg-toggle theme-toggle" role="group" aria-label="Theme">
              <button className={cx(theme === "dark" && "active")} onClick={() => setTheme("dark")} aria-label="Dark" title="Dark"><Icon name="moon" /></button>
              <button className={cx(theme === "light" && "active")} onClick={() => setTheme("light")} aria-label="Light" title="Light"><Icon name="sun" /></button>
            </div>
          </div>
        </header>

        {route.page === "pharmacies" && <Pharmacies key={fresh} />}
        {route.page === "new" && <NewPharmacy key={fresh} />}
        {route.page === "existing" && <AddExisting key={fresh} />}
        {route.page === "pharmacy" && <PharmacyPage key={`${route.code}-${fresh}`} code={route.code} />}
        {route.page === "servers" && <Servers key={fresh} />}
        {route.page === "admins" && <Admins key={fresh} me={session.admin} onSession={(s) => { saveSession(s); setSession(s); }} />}
        {route.page === "activity" && <Activity key={fresh} />}
      </main>
    </div>
  );
}
