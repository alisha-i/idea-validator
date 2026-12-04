import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Niche } from "../api/types";
import { BarChart } from "../components/Charts";
import { PageTitle, Skeleton } from "../components/Shell";
import { StatusTag } from "./RunPages";

const FILTERS = ["all", "rising", "flat", "saturated"] as const;

/** M7 niche map: named clusters of products with their trend, competition and evidence-backed gaps. */
export function NichesPage() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const [open, setOpen] = useState<string | null>(null);
  const { data, isLoading, error } = useQuery({ queryKey: ["niches"], queryFn: () => api.niches(), staleTime: 300_000 });
  const list = (data?.niches ?? []).filter((n) => filter === "all" || n.status === filter);

  return (
    <>
      <PageTitle command="gonogo niches --by-interest" title="Niche map"
        lead="Products and complaints from the knowledge base, grouped into niches. Rising niches grow; saturated ones are crowded. Gaps are recurring complaints with evidence." />
      <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Filter by trend">
        {FILTERS.map((f) => (
          <button key={f} onClick={() => setFilter(f)} aria-pressed={filter === f}
                  className={`chip px-3 py-1 ${filter === f ? "border-signal bg-signal/15 text-signal" : "hover:border-signal/40"}`}>
            {f}{data && <span className="text-muted">{f === "all" ? data.niches.length : data.niches.filter((n) => n.status === f).length}</span>}
          </button>
        ))}
      </div>
      {isLoading ? <Skeleton lines={8} /> : error ? (
        <p className="panel p-5 font-mono text-sm text-nogo">{(error as Error).message}</p>
      ) : !data?.available ? (
        <div className="panel p-6">
          <p className="font-mono font-semibold">The niche analyst is not running</p>
          <p className="mt-1 text-sm text-muted">Start it and build the map once: <code className="tok-str">docker compose exec analyst python -m src.main analyze</code>. Then reload this page.</p>
        </div>
      ) : list.length === 0 ? (
        <p className="panel p-6 text-sm text-muted">No {filter} niches in the current data.</p>
      ) : (
        <ul className="panel divide-y divide-line overflow-hidden">
          <li className="hidden grid-cols-[1fr_7rem_6rem_6rem_6rem] gap-4 bg-raised/50 px-5 py-2 font-mono text-[0.7rem] text-muted md:grid" aria-hidden>
            <span>niche</span><span>trend</span><span className="text-right">products</span><span className="text-right">gaps</span><span className="text-right">competition</span>
          </li>
          {list.map((n) => <NicheRow key={n.id} n={n} open={open === n.id} onToggle={() => setOpen(open === n.id ? null : n.id)} />)}
        </ul>
      )}
    </>
  );
}

function NicheRow({ n, open, onToggle }: { n: Niche; open: boolean; onToggle: () => void }) {
  const detail = useQuery({ queryKey: ["niche", n.id], queryFn: () => api.niche(n.id), enabled: open, staleTime: 300_000 });
  return (
    <li>
      <button onClick={onToggle} aria-expanded={open}
              className="grid w-full grid-cols-[1fr_auto] items-center gap-4 px-5 py-3 text-left transition-colors hover:bg-raised/40 md:grid-cols-[1fr_7rem_6rem_6rem_6rem]">
        <span className="min-w-0">
          <span className="flex items-center gap-2 font-mono text-sm font-semibold">
            <span className="text-muted" aria-hidden>{open ? "▾" : "▸"}</span>{n.name}
            {!!n.interest_match && <span className="rounded-tight border border-signal/40 px-1 text-[0.65rem] font-normal text-signal">matches you</span>}
          </span>
          <span className="mt-0.5 block truncate pl-5 text-xs text-muted">{n.keywords.slice(0, 6).join(", ")}</span>
        </span>
        <span><StatusTag status={n.status} /></span>
        <span className="num hidden text-right text-sm md:block">{n.size}</span>
        <span className="num hidden text-right text-sm md:block">{n.gaps ?? 0}</span>
        <span className="num hidden text-right text-sm md:block">{n.competition != null ? n.competition.toFixed(2) : "—"}</span>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
                      transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }} className="overflow-hidden border-t border-line bg-raised/20">
            {detail.isLoading || !detail.data ? <div className="p-5"><Skeleton lines={3} /></div> : (
              <div className="grid gap-6 p-5 md:grid-cols-[1.1fr_1fr]">
                <div>
                  <h3 className="text-sm">Launches per month</h3>
                  {detail.data.series.length > 1
                    ? <div className="mt-3"><BarChart title={`Launches per month in ${n.name}`} data={detail.data.series.map((s) => ({ label: s.month, value: s.launches, tip: `${s.launches} launches, ${s.mentions} mentions` }))} height={110} /></div>
                    : <p className="mt-2 font-mono text-xs text-muted">Not enough months of data for a trend.</p>}
                  {detail.data.description && <p className="mt-3 text-sm text-muted">{detail.data.description}</p>}
                </div>
                <div>
                  <h3 className="text-sm">Gaps (recurring complaints)</h3>
                  <ul className="mt-2 space-y-2">
                    {detail.data.gaps.slice(0, 5).map((g) => (
                      <li key={g.id} className="rounded-tight border border-line bg-surface p-3">
                        <p className="text-sm">{g.title}</p>
                        <p className="mt-1 font-mono text-[0.7rem] text-muted">{g.mentions} mentions, evidence <span className="tok-str">{g.evidence_ids.slice(0, 2).join(", ")}</span></p>
                      </li>
                    ))}
                    {detail.data.gaps.length === 0 && <li className="font-mono text-xs text-muted">No recurring complaint found here yet.</li>}
                  </ul>
                  <Link to="/discover" className="btn-link mt-3 inline-block text-xs">Find ideas in this niche</Link>
                </div>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </li>
  );
}
