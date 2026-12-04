import { useMemo, useState } from "react";
import { DIMENSIONS, DIMENSION_LABEL, DIMENSION_QUESTION, type Dimension, type DimensionScore, type Evidence, type Verdict } from "../api/types";
import { pct, verdictMeaning, verdictText, verdictTone } from "../lib/format";
import { EvidenceSheet } from "./EvidenceSheet";

type Props = {
  verdict: Verdict;
  evidence?: Evidence[];
  onWhatIf?: (index: number) => void;
  onChallenge?: (dimension: Dimension, claim: string) => void;
  busy?: boolean;
  compact?: boolean;
};

const GLYPH: Record<string, string> = { GO: "✓", PIVOT: "↻", "NO-GO": "✕", INSUFFICIENT_EVIDENCE: "?" };

/** U6 — the verdict card, laid out like a compiler's result: verdict, gates, six scores with evidence, stability. */
export function VerdictCard({ verdict: v, evidence = [], onWhatIf, onChallenge, busy, compact }: Props) {
  const [sheet, setSheet] = useState<{ ids: string[]; title: string } | null>(null);
  const tone = verdictTone[v.verdict];
  const byDim = useMemo(() => Object.fromEntries(v.scores.map((s) => [s.dimension, s])) as Record<Dimension, DimensionScore>, [v.scores]);
  const insufficient = v.verdict === "INSUFFICIENT_EVIDENCE";

  return (
    <article className="panel overflow-hidden shadow-[0_24px_60px_-40px_rgb(var(--ink)/0.5)]" aria-label={`Verdict: ${verdictText[v.verdict]}`}>
      {/* window bar */}
      <div className="flex items-center gap-2 border-b border-line bg-raised/50 px-4 py-2 font-mono text-xs text-muted">
        <span className="flex gap-1.5" aria-hidden><i className="h-2.5 w-2.5 rounded-full bg-line" /><i className="h-2.5 w-2.5 rounded-full bg-line" /><i className="h-2.5 w-2.5 rounded-full bg-line" /></span>
        <span className="ml-2">verdict.out</span>
        <span className="ml-auto">version {v.version}</span>
      </div>

      {/* verdict head */}
      <header className={`relative grid gap-6 border-b border-line p-6 md:grid-cols-[1fr_auto] ${insufficient ? "hatch" : ""}`}>
        <span aria-hidden className={`pointer-events-none absolute inset-y-0 left-0 w-1 ${tone.fill}`} />
        <div>
          <p className="font-mono text-xs text-muted"><span className="text-go">❯</span> verdict engine (fixed rules) returned</p>
          <div className="mt-2 flex items-baseline gap-3">
            <span aria-hidden className={`font-mono text-3xl md:text-4xl ${tone.text}`}>{GLYPH[v.verdict]}</span>
            <h2 data-testid="verdict-word" className={`num animate-type text-5xl font-extrabold leading-none tracking-tight md:text-6xl ${tone.text}`}>
              {verdictText[v.verdict]}
            </h2>
            <span aria-hidden className="caret" />
          </div>
          <p className="mt-4 max-w-prose text-base">{verdictMeaning[v.verdict]}</p>
          {v.reason && <p className="mt-1 max-w-prose font-mono text-xs text-muted">{v.reason}</p>}
        </div>
        {!insufficient && v.score != null && (
          <dl className="grid grid-cols-3 gap-6 self-end md:min-w-[11rem] md:grid-cols-1 md:gap-3 md:text-right">
            <div><dt className="font-mono text-xs text-muted">score</dt><dd className="num text-4xl font-bold">{v.score.toFixed(1)}<span className="text-base text-muted">/100</span></dd></div>
            <div>
              <dt className="font-mono text-xs text-muted">confidence</dt>
              <dd className="num flex items-center gap-2 text-xl font-semibold md:justify-end">
                <Gauge value={v.confidence} />{pct(v.confidence)}
              </dd>
            </div>
            <div>
              <dt className="font-mono text-xs text-muted">stability</dt>
              <dd className={`inline-flex items-center gap-1.5 rounded-tight border px-2 py-0.5 font-mono text-sm font-semibold ${v.stability === "BORDERLINE" ? "hatch border-pivot/60 text-pivot" : "border-go/50 text-go"}`}>
                {v.stability === "BORDERLINE" ? "Borderline" : "Stable"}
              </dd>
            </div>
          </dl>
        )}
      </header>

      {/* U10 — what was missing */}
      {insufficient && (
        <section className="border-b border-line p-6" aria-labelledby="missing-h">
          <h3 id="missing-h" className="text-lg">What's missing</h3>
          <ul className="mt-3 space-y-1.5 font-mono text-sm">
            {(v.missing.length ? v.missing : ["Evidence too thin to score."]).map((m) => (
              <li key={m} className="flex gap-2"><span aria-hidden className="text-unknown">[ ]</span>{m}</li>
            ))}
          </ul>
          <p className="mt-3 text-sm text-muted">Gather more evidence (run a deep search) or describe the idea in more detail, then validate again.</p>
        </section>
      )}

      {/* gates */}
      <section className="border-b border-line px-6 py-4" aria-labelledby="gates-h">
        <h3 id="gates-h" className="sr-only">Hard gates</h3>
        <ol className="grid gap-2 sm:grid-cols-4" data-testid="gates">
          {(["evidence", "feasibility", "risk", "duplicate"] as const).map((g, i) => {
            const st = v.gates[g] ?? "skipped";
            return (
              <li key={g} title={v.gate_reasons[g] ?? ""}
                  className={`rounded-tight border px-3 py-2 font-mono text-sm transition-colors ${st === "pass" ? "border-line bg-raised/40" : st === "fail" ? "border-nogo/60 bg-nogo/10" : "border-dashed border-line text-muted"}`}>
                <span className="text-xs text-muted">gate {i + 1}</span>
                <span className="flex items-center gap-1.5 font-semibold">
                  <GateIcon status={st} /> {g}
                </span>
                {st === "fail" && <span className="block text-xs text-nogo">{v.gate_reasons[g]}</span>}
              </li>
            );
          })}
        </ol>
      </section>

      {/* six checks */}
      <section className="px-6 py-5" aria-labelledby="poll-h">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4">
          <h3 id="poll-h" className="text-lg">Six checks</h3>
          <p className="font-mono text-xs text-muted">scored 0 to 5, weighted by your goal</p>
        </div>
        <ul className="mt-3 divide-y divide-line/70">
          {DIMENSIONS.map((d, i) => {
            const s = byDim[d];
            if (!s) return null;
            return (
              <DimensionRow key={d} index={i} dim={d} s={s} weight={v.weights[d]} floor={d !== "learning" ? v.thresholds.floor : undefined}
                weakest={v.weakest_dimension === d} compact={compact}
                onEvidence={() => setSheet({ ids: s.evidence_ids, title: DIMENSION_LABEL[d] })}
                onChallenge={onChallenge && !s.abstained ? () => onChallenge(d, s.reason) : undefined} busy={busy} />
            );
          })}
        </ul>
      </section>

      {/* stability + what would make GO */}
      {!compact && (v.sensitivity.runs > 0 || v.what_would_make_go.length > 0) && (
        <section className="grid gap-6 border-t border-line bg-raised/30 p-6 md:grid-cols-2">
          {v.sensitivity.runs > 0 && (
            <div>
              <h3 className="text-base">How stable is this?</h3>
              <p className="mt-1 text-sm">
                We re-ran the verdict {v.sensitivity.runs} times with each weight moved ±20% and the least certain score moved by one point.
                {v.sensitivity.flipped === 0 ? " It never changed." : ` It changed ${v.sensitivity.flipped} time${v.sensitivity.flipped > 1 ? "s" : ""}:`}
              </p>
              <div className="mt-3 flex gap-[3px]" aria-hidden>
                {Array.from({ length: v.sensitivity.runs }).map((_, i) => (
                  <span key={i} className={`h-4 flex-1 rounded-[2px] ${i < v.sensitivity.flipped ? "bg-pivot" : "bg-go/40"}`} />
                ))}
              </div>
              {v.sensitivity.flipped > 0 && (
                <ul className="mt-3 space-y-1 font-mono text-xs">
                  {v.sensitivity.flips.slice(0, 4).map((f) => (
                    <li key={f.label} className="flex justify-between gap-3 border-b border-dashed border-line pb-1">
                      <span>{f.label.replace(/_/g, " ")}</span>
                      <span className={`num font-semibold ${verdictTone[f.verdict].text}`}>{verdictText[f.verdict]} at {f.score.toFixed(1)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {v.what_would_make_go.length > 0 && (
            <div>
              <h3 className="text-base">What would make this GO?</h3>
              <ul className="mt-2 space-y-2">
                {v.what_would_make_go.map((c, i) => (
                  <li key={c.change} className="rounded-tight border border-line bg-surface p-3 transition-colors hover:border-signal/50">
                    <p className="font-mono text-sm"><span className="text-go">+</span> {c.change}</p>
                    <div className="mt-2 flex items-center justify-between gap-3">
                      <span className="text-xs text-muted">
                        Engine estimate: <span className={`font-semibold ${verdictTone[c.new_verdict].text}`}>{verdictText[c.new_verdict]}</span>
                        {c.new_score != null && <> at {c.new_score.toFixed(1)}</>}{c.stable ? ", stable" : ", borderline"}
                      </span>
                      {onWhatIf && (
                        <button className="btn-quiet px-3 py-1 text-xs" disabled={busy} onClick={() => onWhatIf(i)}>
                          Apply as version {v.version + 1}
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      <footer className="flex flex-wrap gap-x-4 gap-y-1 border-t border-line bg-raised/30 px-6 py-3 font-mono text-[0.7rem] text-muted">
        <span>engine {v.versions.engine ?? "—"}</span><span>rubrics {v.versions.rubrics ?? "—"}</span>
        <span>weights {v.versions.profile_weights ?? "—"}</span>
        <span>GO ≥ {v.thresholds.T_go}</span><span>NO-GO &lt; {v.thresholds.T_no}</span><span>floor {v.thresholds.floor}</span>
        <span className="tok-com">// The verdict is computed by fixed rules, not by a language model.</span>
      </footer>

      <EvidenceSheet open={!!sheet} onClose={() => setSheet(null)} title={sheet?.title ?? ""}
        items={evidence.filter((e) => sheet?.ids.includes(e.evidence_id))} ids={sheet?.ids ?? []} />
    </article>
  );
}

function Gauge({ value }: { value: number }) {
  const r = 9, c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 24 24" className="h-6 w-6 -rotate-90" aria-hidden>
      <circle cx="12" cy="12" r={r} fill="none" stroke="rgb(var(--line))" strokeWidth="3" />
      <circle cx="12" cy="12" r={r} fill="none" stroke="rgb(var(--signal))" strokeWidth="3" strokeLinecap="round"
              strokeDasharray={`${c * value} ${c}`} style={{ transition: "stroke-dasharray .8s cubic-bezier(.2,.8,.2,1)" }} />
    </svg>
  );
}

function GateIcon({ status }: { status: string }) {
  if (status === "pass") return <svg aria-label="passed" width="14" height="14" viewBox="0 0 14 14"><path d="M2 7.5l3 3 7-7" stroke="rgb(var(--go))" strokeWidth="2" fill="none" /></svg>;
  if (status === "fail") return <svg aria-label="failed" width="14" height="14" viewBox="0 0 14 14"><path d="M3 3l8 8M11 3l-8 8" stroke="rgb(var(--nogo))" strokeWidth="2" /></svg>;
  return <svg aria-label="not checked" width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="7" r="4" stroke="currentColor" strokeDasharray="2 2" fill="none" /></svg>;
}

type RowProps = {
  dim: Dimension; s: DimensionScore; weight?: number; floor?: number; weakest?: boolean; compact?: boolean; index?: number;
  onEvidence: () => void; onChallenge?: () => void; busy?: boolean;
};

/** One check: a 0–5 track. Bar opacity follows confidence; the dashed tick is the floor; the bar fills on mount. */
export function DimensionRow({ dim, s, weight, floor, weakest, compact, index = 0, onEvidence, onChallenge, busy }: RowProps) {
  const pctScore = (s.score / 5) * 100;
  const low = floor != null && s.score < floor;
  return (
    <li className={`group grid gap-x-6 gap-y-2 py-3 ${compact ? "md:grid-cols-[10.5rem_1fr_auto]" : "md:grid-cols-[minmax(0,14rem)_1fr_auto]"}`} data-testid={`dim-${dim}`}>
      <div>
        <p className="font-mono text-sm font-semibold">
          {DIMENSION_LABEL[dim]}
          {weakest && <span className="ml-2 rounded-tight border border-pivot/40 bg-pivot/10 px-1.5 py-0.5 text-[0.7rem] font-medium text-pivot">weakest</span>}
        </p>
        {!compact && <p className="text-xs text-muted">{DIMENSION_QUESTION[dim]}</p>}
      </div>
      <div className="self-center">
        {s.abstained ? (
          <div className="hatch h-2.5 rounded-[3px] border border-dashed border-line" role="img" aria-label="No score: not enough evidence" />
        ) : (
          <div className="relative h-2.5 rounded-[3px] bg-raised" role="meter" aria-valuemin={0} aria-valuemax={5}
               aria-valuenow={s.score} aria-label={`${DIMENSION_LABEL[dim]} ${s.score} of 5`}>
            <div className={`absolute inset-y-0 left-0 origin-left animate-fill rounded-[3px] ${low ? "bg-nogo" : "bg-signal"}`}
                 style={{ width: `${pctScore}%`, opacity: 0.35 + 0.65 * s.confidence, animationDelay: `${index * 70}ms` }} />
            {[1, 2, 3, 4].map((t) => <span key={t} aria-hidden className="absolute top-0 h-2.5 w-px bg-surface" style={{ left: `${t * 20}%` }} />)}
            {floor != null && <span aria-hidden title={`floor ${floor}`} className={`absolute -top-1 h-[18px] border-l-2 border-dashed ${low ? "border-nogo" : "border-muted/50"}`} style={{ left: `${(floor / 5) * 100}%` }} />}
          </div>
        )}
        {!compact && s.reason && <p className="mt-1.5 text-sm text-muted">{s.reason}</p>}
      </div>
      <div className="flex items-center gap-3 md:justify-end">
        <span className="num w-10 text-right text-xl font-bold">{s.abstained ? "—" : s.score.toFixed(1)}</span>
        <span className="w-24 whitespace-nowrap font-mono text-[0.7rem] leading-snug text-muted">
          {weight != null && <>weight {weight.toFixed(0)}<br /></>}{pct(s.confidence)} confident
        </span>
        {s.evidence_ids.length > 0 && (
          <button className="btn-link text-xs" onClick={onEvidence}>{s.evidence_ids.length} source{s.evidence_ids.length > 1 ? "s" : ""}</button>
        )}
        {onChallenge && !compact && (
          <button className="font-mono text-xs text-muted underline-offset-4 transition-colors hover:text-nogo hover:underline" disabled={busy} onClick={onChallenge}>
            Challenge
          </button>
        )}
      </div>
    </li>
  );
}
