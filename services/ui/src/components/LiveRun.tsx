import * as Dialog from "@radix-ui/react-dialog";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import type { RunEvent } from "../api/types";
import { agentName, usd } from "../lib/format";
import type { Approval, Question } from "../lib/useRun";

const SCORERS = ["demand_scorer", "competition_scorer", "feasibility_scorer", "risk_scorer"];
const KIND_TAG: Record<string, string> = {
  agent_started: "run", tool_call: "tool", llm_call: "model", decision: "rule", question: "ask", approval_required: "wait",
  evidence: "data", verdict: "done", challenge: "check", cache_hit: "cache", error: "error", debate_round: "debate",
  niches: "data", ideas_proposed: "idea",
};

/** U3 — watch the agents work, as a live terminal: current step, the four parallel scorers, tool/model calls, spend. */
export function LiveRun({ events, cost, budget, done }: { events: RunEvent[]; cost: number; budget: number; done: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  const logRef = useRef<HTMLOListElement>(null);
  const steps = events.filter((e) => KIND_TAG[e.type]).filter((e) => !(e.type === "decision" && e.data.tool === "transition"));
  const current = [...events].reverse().find((e) => e.type === "agent_started");
  const scorerState = (name: string) => {
    const calls = events.filter((e) => e.agent === name && e.type === "llm_call");
    if (calls.length === 0) return "waiting";
    return calls.some((c) => c.data.error) ? "error" : "done";
  };
  const share = budget > 0 ? Math.min(1, cost / budget) : 0;
  useEffect(() => { // follow the tail like `tail -f`, unless the user scrolled up
    const el = logRef.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 80) el.scrollTo?.({ top: el.scrollHeight, behavior: "smooth" });
  }, [steps.length]);

  return (
    <section className="panel overflow-hidden" aria-labelledby="live-h" aria-live="polite" aria-busy={!done}>
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line bg-raised/50 px-5 py-3">
        <div className="flex items-center gap-3">
          <span className={`h-2 w-2 rounded-full ${done ? "bg-go" : "animate-pulse bg-signal"}`} aria-hidden />
          <div>
            <h2 id="live-h" className="text-sm">{done ? "Run finished" : "Agents at work"}</h2>
            <p className="font-mono text-xs text-muted">{done ? `${steps.length} steps recorded` : `Now: ${agentName(current?.agent)}`}</p>
          </div>
        </div>
        <div className="w-60" aria-label={`Spent ${usd(cost)} of ${usd(budget)}`}>
          <div className="flex justify-between font-mono text-xs text-muted"><span>spend</span><span className="num text-ink">{usd(cost)} <span className="text-muted">of {usd(budget)}</span></span></div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-[2px] bg-line/70">
            <div className={`h-1.5 rounded-[2px] transition-[width] duration-700 ease-out ${share > 0.9 ? "bg-nogo" : "bg-signal"}`} style={{ width: `${share * 100}%` }} />
          </div>
        </div>
      </div>

      {/* the four scorers run in parallel — four lanes */}
      <ol className="grid grid-cols-2 gap-px border-b border-line bg-line md:grid-cols-4" aria-label="Parallel scorers">
        {SCORERS.map((s) => {
          const st = scorerState(s);
          return (
            <li key={s} className="relative flex items-center gap-2 overflow-hidden bg-surface px-4 py-2.5 font-mono text-xs">
              <span className={`h-2 w-2 rounded-full ${st === "done" ? "bg-go" : st === "error" ? "bg-nogo" : done ? "bg-line" : "animate-pulse bg-signal"}`} aria-hidden />
              <span className={st === "waiting" ? "text-muted" : ""}>{agentName(s)}</span>
              <span className="ml-auto text-muted">{st === "done" ? "ok" : st === "error" ? "err" : done ? "skip" : "…"}</span>
              {st === "waiting" && !done && <span aria-hidden className="absolute inset-x-0 bottom-0 h-px animate-scan bg-gradient-to-r from-transparent via-signal to-transparent" />}
            </li>
          );
        })}
      </ol>

      <ol ref={logRef} className="max-h-80 overflow-y-auto bg-paper/60 px-2 py-2 font-mono text-[0.78rem]" data-testid="timeline">
        <AnimatePresence initial={false}>
          {steps.map((e, i) => {
            const key = e.id ?? `${i}`;
            const expandable = e.type === "tool_call" || e.type === "llm_call" || e.type === "decision";
            const bad = e.type === "error" || e.data?.error;
            return (
              <motion.li key={key} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.18 }}>
                <button className="flex w-full gap-3 rounded-[3px] px-2 py-1 text-left transition-colors hover:bg-raised disabled:cursor-default disabled:hover:bg-transparent"
                        disabled={!expandable} onClick={() => setOpen(open === key ? null : key)} aria-expanded={expandable ? open === key : undefined}>
                  <span className="w-8 shrink-0 text-right text-muted/60">{String(i + 1).padStart(3, "0")}</span>
                  <span className={`w-12 shrink-0 ${bad ? "text-nogo" : e.type === "verdict" ? "text-go" : e.type === "approval_required" ? "text-pivot" : "text-signal"}`}>{KIND_TAG[e.type]}</span>
                  <span className="min-w-0 flex-1">
                    <span className="text-ink">{agentName(e.agent)}</span>{" "}
                    <span className="text-muted">{describe(e)}</span>
                    {e.data?.cache_hit && <span className="ml-2 chip">cache hit</span>}
                  </span>
                  {typeof e.data?.cost_usd === "number" && e.data.cost_usd > 0 && <span className="num shrink-0 text-pivot">{usd(e.data.cost_usd)}</span>}
                  {expandable && <span className="shrink-0 text-muted" aria-hidden>{open === key ? "▾" : "▸"}</span>}
                </button>
                <AnimatePresence initial={false}>
                  {open === key && (
                    <motion.pre initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
                                className="mx-2 mb-1 ml-[6.5rem] overflow-hidden whitespace-pre-wrap break-words rounded-[3px] border border-line bg-surface p-2 text-[0.72rem] text-muted">
                      {JSON.stringify(e.data, null, 2)}
                    </motion.pre>
                  )}
                </AnimatePresence>
              </motion.li>
            );
          })}
        </AnimatePresence>
        {!done && <li className="px-2 py-1 pl-[6.25rem] text-muted"><span className="caret" aria-hidden /></li>}
      </ol>
    </section>
  );
}

function describe(e: RunEvent): string {
  const d = e.data ?? {};
  switch (e.type) {
    case "agent_started": return "started";
    case "llm_call": return d.error ? `failed: ${d.error}` : `scored ${d.model ? `with ${d.model}` : ""} in ${Math.round(d.latency_ms ?? 0)} ms`;
    case "tool_call": return `called ${d.tool ?? "a tool"}${d.latency_ms ? ` (${Math.round(d.latency_ms)} ms)` : ""}`;
    case "decision": return `decided: ${d.tool}`;
    case "evidence": return `found ${d.n_items} evidence items from ${d.n_sources} sources on ${d.n_platforms} platforms`;
    case "verdict": return `${d.preliminary ? "preliminary " : ""}verdict ${d.verdict}${d.score != null ? ` at ${Number(d.score).toFixed(1)}` : ""}`;
    case "challenge": return d.decision ? `${d.decision} the claim` : `kept ${d.accepted?.length ?? 0} of ${d.objections?.length ?? 0} objections`;
    case "question": return "asked you a question";
    case "approval_required": return `needs approval for ${usd(d.estimated_cost_usd)}`;
    case "cache_hit": return "reused a cached verdict";
    case "debate_round": return `round ${d.round}: ${d.kept ?? 0} of ${d.objections ?? 0} objections backed by evidence, dropped ${d.dropped}, ${d.survivors} ideas left`;
    case "niches": return `picked ${d.niches?.map((n: { name: string; status?: string }) => n.status ? `${n.name} (${n.status})` : n.name).join(", ")}`;
    case "ideas_proposed": return `${d.count} ideas on the table${d.by ? ` (${d.by === "llm" ? "language model" : "baseline"})` : ""}`;
    case "error": return d.message;
    default: return e.type;
  }
}

/** U5 — a clarifying question, shown only when its answer can change the result. */
export function QuestionPrompt({ q, onAnswer }: { q: Question; onAnswer: (v: string) => Promise<void> }) {
  const [value, setValue] = useState("");
  const [sending, setSending] = useState(false);
  const send = async (v: string) => { setSending(true); try { await onAnswer(v); } finally { setSending(false); } };
  return (
    <motion.section initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="panel border-signal/60 p-5 shadow-[0_0_0_4px_rgb(var(--signal)/0.08)]" aria-labelledby="q-h">
      <p className="font-mono text-xs text-signal">? input needed</p>
      <h2 id="q-h" className="mt-1 text-lg">{q.text}</h2>
      {q.why && <p className="mt-1 text-sm text-muted">Why we ask: {q.why}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        {q.options?.map((o) => (
          <button key={o} className="btn-quiet" disabled={sending} onClick={() => send(`${o} hours`)}>{o} hours</button>
        ))}
      </div>
      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (value.trim()) void send(value); }}>
        <label className="sr-only" htmlFor="q-answer">Your answer</label>
        <input id="q-answer" className="field max-w-xs font-mono" inputMode="numeric" placeholder="Or type a number of hours"
               value={value} onChange={(e) => setValue(e.target.value)} />
        <button className="btn-primary" disabled={sending || !value.trim()}>Send answer</button>
      </form>
    </motion.section>
  );
}

/** U4 — the run is paused until the user approves or declines the extra spend. */
export function ApprovalDialog({ approval, onDecide }: { approval: Approval | null; onDecide: (ok: boolean) => Promise<void> }) {
  const [sending, setSending] = useState(false);
  const decide = async (ok: boolean) => { setSending(true); try { await onDecide(ok); } finally { setSending(false); } };
  return (
    <Dialog.Root open={!!approval}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-paper/70 backdrop-blur-[2px]" />
        <Dialog.Content className="panel fixed left-1/2 top-1/2 z-50 w-[min(92vw,30rem)] -translate-x-1/2 -translate-y-1/2 animate-pop overflow-hidden shadow-2xl"
                        onEscapeKeyDown={(e) => e.preventDefault()} onPointerDownOutside={(e) => e.preventDefault()}>
          <div className="border-b border-line bg-pivot/10 px-6 py-2 font-mono text-xs text-pivot">run paused, waiting for you</div>
          <div className="p-6">
            <Dialog.Title className="text-lg">Approve a deep search?</Dialog.Title>
            <Dialog.Description className="mt-2 text-sm">{approval?.message}</Dialog.Description>
            {approval && (
              <dl className="mt-4 grid grid-cols-3 gap-px overflow-hidden rounded-tight border border-line bg-line text-sm">
                <div className="bg-raised p-3"><dt className="font-mono text-xs text-muted">spent so far</dt><dd className="num font-semibold">{usd(approval.cost_usd)}</dd></div>
                <div className="bg-raised p-3"><dt className="font-mono text-xs text-muted">budget</dt><dd className="num font-semibold">{usd(approval.budget_usd)}</dd></div>
                <div className="bg-raised p-3"><dt className="font-mono text-xs text-muted">this step</dt><dd className="num font-semibold text-pivot">{usd(approval.estimated_cost_usd)}</dd></div>
              </dl>
            )}
            <p className="mt-3 text-xs text-muted">Declining keeps the current evidence and finishes the run.</p>
            <div className="mt-5 flex justify-end gap-2">
              <button className="btn-quiet" disabled={sending} onClick={() => decide(false)}>Decline</button>
              <button className="btn-primary" disabled={sending} onClick={() => decide(true)}>Approve {approval ? usd(approval.estimated_cost_usd) : ""}</button>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
