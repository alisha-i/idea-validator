import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../lib/auth";
import { CommandPalette, useCommandPalette } from "./CommandPalette";

/** Every page is a "file" in the decision IDE: the tab name tells you where you are. */
export const NAV = [
  { to: "/validate", label: "Validate", file: "validate.idea", icon: "play" },
  { to: "/discover", label: "Discover", file: "discover.run", icon: "spark" },
  { to: "/niches", label: "Niches", file: "niches.map", icon: "map" },
  { to: "/ideas", label: "History", file: "history.log", icon: "log" },
  { to: "/ops", label: "Ops", file: "ops.metrics", icon: "pulse" },
  { to: "/profile", label: "Profile", file: "profile.yaml", icon: "user" },
] as const;

export function Icon({ name, className = "h-[18px] w-[18px]" }: { name: string; className?: string }) {
  const p = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  const paths: Record<string, ReactNode> = {
    play: <path {...p} d="M7 5.5v13l11-6.5z" />,
    spark: <path {...p} d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18" />,
    map: <path {...p} d="M9 4 3 6.5v13L9 17l6 2.5 6-2.5V4l-6 2.5zM9 4v13M15 6.5v13" />,
    log: <path {...p} d="M5 6h14M5 12h14M5 18h9M3 6h.01M3 12h.01M3 18h.01" />,
    pulse: <path {...p} d="M3 12h4l2.5-6 5 12 2.5-6h4" />,
    user: <path {...p} d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20c1.5-3.5 4.3-5 7.5-5s6 1.5 7.5 5" />,
    search: <path {...p} d="m20 20-4.5-4.5M10.5 17a6.5 6.5 0 1 1 0-13 6.5 6.5 0 0 1 0 13z" />,
    sun: <path {...p} d="M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />,
    moon: <path {...p} d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />,
    out: <path {...p} d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10" />,
  };
  return <svg viewBox="0 0 24 24" className={className} aria-hidden>{paths[name]}</svg>;
}

export function Brand({ className = "" }: { className?: string }) {
  return (
    <Link to="/" className={`group inline-flex items-center gap-2 font-mono text-sm font-semibold tracking-tight ${className}`}>
      <span className="grid h-7 w-7 place-items-center rounded-[6px] border border-line bg-raised" aria-hidden>
        <svg viewBox="0 0 24 24" className="h-4 w-4"><path d="m5 12.5 4 4 9-9" fill="none" stroke="rgb(var(--go))" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </span>
      <span>go<span className="text-muted">/</span>no-go</span>
    </Link>
  );
}

export function useTheme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch { /* storage unavailable */ }
  }, [dark]);
  return { dark, toggle: () => setDark((d) => !d) };
}

export function ThemeToggle() {
  const { dark, toggle } = useTheme();
  return (
    <button className="btn-quiet h-8 w-8 p-0" onClick={toggle} aria-pressed={dark} aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
            title={dark ? "Light theme" : "Dark theme"}>
      <Icon name={dark ? "sun" : "moon"} className="h-4 w-4" />
    </button>
  );
}

function StatusBar() {
  const { data: profile } = useQuery({ queryKey: ["profile"], queryFn: api.getProfile, staleTime: 60_000 });
  const loc = useLocation();
  const hours = profile ? profile.hours_per_week * profile.weeks_available * profile.team_size : null;
  const cell = "flex items-center gap-1.5 border-r border-line px-3 last:border-r-0";
  return (
    <footer className="flex h-7 shrink-0 items-stretch overflow-x-auto border-t border-line bg-surface font-mono text-[0.7rem] text-muted"
            aria-label="Status bar">
      <span className={`${cell} text-go`}><span className="h-1.5 w-1.5 rounded-full bg-go" aria-hidden />connected</span>
      <span className={cell}>{loc.pathname}</span>
      {profile && <span className={cell}>profile v{profile.profile_version ?? 1}</span>}
      {hours != null && <span className={cell}>{hours.toLocaleString()} h available</span>}
      {profile && <span className={cell}>goal {profile.goal.replace("_", " ")}</span>}
      <span className={`${cell} ml-auto`}>rubrics r1</span>
      <span className={cell}>engine m11@v1</span>
      <span className={cell}><span className="kbd">Ctrl</span><span className="kbd">K</span> commands</span>
    </footer>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const palette = useCommandPalette();
  const current = NAV.find((n) => loc.pathname.startsWith(n.to)) ?? (loc.pathname.startsWith("/runs") ? { file: "run.log", label: "Run" } : { file: "compare.diff", label: "Compare" });
  const doLogout = async () => { await logout(); nav("/"); };

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 btn-primary">Skip to content</a>
      {/* title bar */}
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-surface px-3">
        <Brand />
        <span className="hidden font-mono text-xs text-muted md:inline">~/projects/<span className="text-ink">{current.file}</span></span>
        <button onClick={palette.open}
                className="mx-auto hidden h-8 w-full max-w-sm items-center gap-2 rounded-tight border border-line bg-raised/60 px-3 font-mono text-xs text-muted transition-colors hover:border-signal/50 sm:flex">
          <Icon name="search" className="h-3.5 w-3.5" /> Jump to a page or action
          <span className="ml-auto flex gap-1"><span className="kbd">Ctrl</span><span className="kbd">K</span></span>
        </button>
        <div className="ml-auto flex items-center gap-2 sm:ml-0">
          <span className="hidden max-w-[10rem] truncate font-mono text-xs text-muted lg:inline">{user?.name || user?.email}</span>
          <ThemeToggle />
          <button className="btn-quiet h-8 w-8 p-0" onClick={doLogout} aria-label="Log out" title="Log out"><Icon name="out" className="h-4 w-4" /></button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* activity rail */}
        <nav aria-label="Main" className="hidden w-14 shrink-0 flex-col items-center gap-1 border-r border-line bg-surface py-3 md:flex">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} title={n.label} aria-label={n.label}
              className={({ isActive }) => `group relative grid h-10 w-10 place-items-center rounded-tight transition-colors ${isActive ? "bg-raised text-signal" : "text-muted hover:bg-raised hover:text-ink"}`}>
              {({ isActive }) => (<>
                {isActive && <motion.span layoutId="rail-active" className="absolute -left-2 top-2 h-6 w-[3px] rounded-r bg-signal" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
                <Icon name={n.icon} />
                <span className="pointer-events-none absolute left-12 z-30 whitespace-nowrap rounded-tight border border-line bg-surface px-2 py-1 font-mono text-xs text-ink opacity-0 shadow-lg transition-opacity group-hover:opacity-100">{n.label}</span>
              </>)}
            </NavLink>
          ))}
        </nav>

        <div className="flex min-w-0 flex-1 flex-col">
          {/* tab strip */}
          <div className="flex h-9 shrink-0 items-stretch overflow-x-auto border-b border-line bg-paper" role="tablist" aria-label="Open pages">
            {NAV.map((n) => {
              const active = loc.pathname.startsWith(n.to);
              return (
                <NavLink key={n.to} to={n.to} role="tab" aria-selected={active}
                  className={`relative flex items-center gap-2 border-r border-line px-4 font-mono text-xs transition-colors ${active ? "bg-surface text-ink" : "text-muted hover:text-ink"}`}>
                  {active && <motion.span layoutId="tab-active" className="absolute inset-x-0 top-0 h-[2px] bg-signal" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
                  <Icon name={n.icon} className="h-3.5 w-3.5" />{n.file}
                </NavLink>
              );
            })}
          </div>
          <main id="main" className="grid-bg min-h-0 flex-1 overflow-y-auto">
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={loc.pathname} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }}
                          transition={{ duration: 0.18, ease: [0.2, 0.8, 0.2, 1] }}
                          className="mx-auto w-full max-w-5xl px-5 py-8 md:px-10 md:py-10">
                {children}
              </motion.div>
            </AnimatePresence>
          </main>
        </div>
      </div>
      <StatusBar />
      <CommandPalette {...palette} />
    </div>
  );
}

/** Page header written like a shell prompt: the command you are running, then what it does. */
export function PageTitle({ title, lead, command }: { title: string; lead?: string; command?: string }) {
  return (
    <header className="mb-7">
      {command && <p className="mb-2 font-mono text-xs text-muted"><span className="text-go">❯</span> {command}</p>}
      <h1 className="text-2xl md:text-3xl">{title}</h1>
      {lead && <p className="mt-2 max-w-prose text-base text-muted">{lead}</p>}
    </header>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="flex gap-2 rounded-tight border border-nogo/40 bg-nogo/10 px-3 py-2 font-mono text-sm text-nogo">
      <span aria-hidden>✕</span>{message}
    </p>
  );
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="panel space-y-3 p-5" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="relative h-3 overflow-hidden rounded bg-raised" style={{ width: `${90 - i * 17}%` }}>
          <span className="absolute inset-0 animate-scan bg-gradient-to-r from-transparent via-line/70 to-transparent" />
        </div>
      ))}
    </div>
  );
}
