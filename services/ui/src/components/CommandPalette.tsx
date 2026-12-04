import * as Dialog from "@radix-ui/react-dialog";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Icon, NAV } from "./Shell";

type Cmd = { id: string; label: string; hint: string; icon: string; run: () => void };

export function useCommandPalette() {
  const [isOpen, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen((o) => !o); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return { isOpen, open: useCallback(() => setOpen(true), []), close: useCallback(() => setOpen(false), []) };
}

/** Ctrl/⌘+K: jump to any page or run an action without the mouse. */
export function CommandPalette({ isOpen, close }: { isOpen: boolean; open: () => void; close: () => void }) {
  const nav = useNavigate();
  const { logout } = useAuth();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const cmds: Cmd[] = useMemo(() => [
    ...NAV.map((n) => ({ id: n.to, label: `Open ${n.file}`, hint: n.label, icon: n.icon, run: () => nav(n.to) })),
    { id: "theme", label: "Toggle light / dark theme", hint: "Appearance", icon: "moon", run: () => {
      const dark = document.documentElement.classList.toggle("dark");
      try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch { /* storage unavailable */ }
    } },
    { id: "logout", label: "Log out", hint: "Account", icon: "out", run: async () => { await logout(); nav("/"); } },
  ], [nav, logout]);
  const shown = cmds.filter((c) => `${c.label} ${c.hint}`.toLowerCase().includes(q.toLowerCase()));
  useEffect(() => { setSel(0); }, [q, isOpen]);
  const pick = (c?: Cmd) => { if (!c) return; close(); setQ(""); c.run(); };

  return (
    <Dialog.Root open={isOpen} onOpenChange={(o) => !o && close()}>
      <AnimatePresence>
        {isOpen && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild forceMount>
              <motion.div className="fixed inset-0 z-40 bg-paper/70 backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
            </Dialog.Overlay>
            <Dialog.Content asChild forceMount aria-describedby={undefined}>
              <motion.div initial={{ opacity: 0, scale: 0.97, y: -8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.98 }}
                          transition={{ duration: 0.16, ease: [0.2, 0.8, 0.2, 1] }}
                          className="panel fixed left-1/2 top-[18vh] z-50 w-[min(92vw,34rem)] -translate-x-1/2 overflow-hidden shadow-2xl">
                <Dialog.Title className="sr-only">Command palette</Dialog.Title>
                <div className="flex items-center gap-2 border-b border-line px-4">
                  <span className="font-mono text-go" aria-hidden>❯</span>
                  <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a command"
                         aria-label="Search commands" className="h-12 w-full bg-transparent font-mono text-sm outline-none placeholder:text-muted"
                         onKeyDown={(e) => {
                           if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, shown.length - 1)); }
                           if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
                           if (e.key === "Enter") pick(shown[sel]);
                         }} />
                  <span className="kbd">Esc</span>
                </div>
                <ul className="max-h-80 overflow-y-auto p-1.5" role="listbox" aria-label="Commands">
                  {shown.map((c, i) => (
                    <li key={c.id} role="option" aria-selected={i === sel} onMouseEnter={() => setSel(i)} onClick={() => pick(c)}
                        className={`flex cursor-pointer items-center gap-3 rounded-tight px-3 py-2 font-mono text-sm ${i === sel ? "bg-raised text-ink" : "text-muted"}`}>
                      <Icon name={c.icon} className="h-4 w-4" />{c.label}
                      <span className="ml-auto text-xs text-muted">{c.hint}</span>
                    </li>
                  ))}
                  {shown.length === 0 && <li className="px-3 py-6 text-center font-mono text-sm text-muted">No command matches "{q}"</li>}
                </ul>
              </motion.div>
            </Dialog.Content>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}
