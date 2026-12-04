import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { DIMENSION_LABEL, Verdict, type Dimension, type DiscoverResult, type ValidateResult } from "../api/types";
import { ApprovalDialog, LiveRun, QuestionPrompt } from "../components/LiveRun";
import { ErrorNote, PageTitle, Skeleton } from "../components/Shell";
import { VerdictCard } from "../components/VerdictCard";
import { ChallengeDialog } from "../components/ChallengeDialog";
import { usd, verdictText, verdictTone } from "../lib/format";
import { useRun } from "../lib/useRun";

const EXAMPLES = [
  "A study planner that reads a course outline and builds a weekly revision schedule with reminders.",
  "A tool that turns lecture slides into spaced-repetition flashcards for university students.",
  "A dev journal that writes standup notes automatically from my git commits.",
];

export function ValidatePage() {
  const nav = useNavigate();
  const [idea, setIdea] = useState("");
  const [title, setTitle] = useState("");
  const [budget, setBudget] = useState(0.05);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const run = await api.validate(idea, { title: title || undefined, budget_usd: budget });
      nav(`/runs/${run.run_id}`);
    } catch (err) {
      const msg = (err as Error).message;
      setError(msg);
      if ((err as { code?: string }).code === "profile_required") nav("/profile?welcome=1");
    } finally { setBusy(false); }
  };
  return (
    <>
      <PageTitle command="gonogo validate" title="Validate an idea" lead="Describe what you want to build and who it is for. We'll only ask a question if the answer could change the verdict." />
      <form onSubmit={submit} className="panel space-y-5 p-6">
        <div>
          <label className="label" htmlFor="idea">idea.md</label>
          <div className="flex overflow-hidden rounded-tight border border-line bg-raised/40 transition-[border-color,box-shadow] focus-within:border-signal focus-within:ring-4 focus-within:ring-signal/15">
            <ol aria-hidden className="select-none border-r border-line bg-raised/60 px-3 py-2 text-right font-mono text-xs leading-[1.6rem] text-muted/60">
              {Array.from({ length: Math.max(6, idea.split("\n").length) }).map((_, i) => <li key={i}>{i + 1}</li>)}
            </ol>
            <textarea id="idea" className="min-h-[10rem] w-full resize-y bg-transparent px-3 py-2 font-mono text-[0.85rem] leading-[1.6rem] text-ink outline-none placeholder:text-muted/60"
                      value={idea} onChange={(e) => setIdea(e.target.value)} minLength={15} maxLength={4000} required spellCheck
                      placeholder="Who has the problem, what is painful today, and what your product does about it." />
          </div>
          <p className="mt-1 text-right font-mono text-[0.7rem] text-muted">{idea.length} / 4000</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <span className="font-mono text-xs text-muted">try</span>
            {EXAMPLES.map((x) => <button type="button" key={x} className="chip hover:border-signal/60 hover:text-signal" onClick={() => setIdea(x)}>{x.slice(0, 42)}…</button>)}
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-[1fr_14rem]">
          <div><label className="label" htmlFor="title">short name (optional)</label>
            <input id="title" className="field" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} /></div>
          <div><label className="label" htmlFor="budget">spending cap for this run</label>
            <select id="budget" className="field num" value={budget} onChange={(e) => setBudget(Number(e.target.value))}>
              {[0.01, 0.05, 0.1, 0.25].map((b) => <option key={b} value={b}>{usd(b)}</option>)}
            </select></div>
        </div>
        <ErrorNote message={error} />
        <div className="flex items-center gap-3"><button className="btn-primary px-5 py-2.5" disabled={busy || idea.trim().length < 15}>{busy ? "Starting…" : "Validate idea"}</button><span className="font-mono text-xs text-muted">runs evidence search, 4 scorers, the verdict engine and a stability check</span></div>
      </form>
    </>
  );
}

export function DiscoverPage() {
  const nav = useNavigate();
  const { data: profile } = useQuery({ queryKey: ["profile"], queryFn: api.getProfile });
  const niches = useQuery({ queryKey: ["niches"], queryFn: () => api.niches(), staleTime: 300_000 });
  const [niche, setNiche] = useState("");
  const [count, setCount] = useState(5);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { nav(`/runs/${(await api.discover(niche, count, 0.25)).run_id}`); }
    catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };
  const top = (niches.data?.niches ?? []).slice(0, 8);
  return (
    <>
      <PageTitle command="gonogo discover" title="Discover ideas" lead="We look for recurring complaints and gaps in the collected data, propose ideas that fit your profile, let a skeptic attack them, and validate the survivors." />
      <form onSubmit={submit} className="panel space-y-6 p-6">
        <div>
          <label className="label" htmlFor="niche">niche (optional)</label>
          <input id="niche" className="field font-mono" value={niche} onChange={(e) => setNiche(e.target.value)} placeholder="Leave empty to use your interests" />
          {profile?.interests?.length ? (
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-xs text-muted">your interests</span>
              {profile.interests.map((i) => <button type="button" key={i} className="chip hover:border-signal/60 hover:text-signal" onClick={() => setNiche(i)}>{i}</button>)}
            </div>
          ) : null}
        </div>
        {niches.isLoading ? <Skeleton lines={2} /> : top.length > 0 && (
          <fieldset>
            <legend className="label">or pick a niche from the data (ranked by your interests)</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {top.map((n) => (
                <button type="button" key={n.id} onClick={() => setNiche(n.name)} aria-pressed={niche === n.name}
                        className={`flex items-center gap-3 rounded-tight border p-3 text-left transition-[border-color,background-color] ${niche === n.name ? "border-signal bg-signal/10" : "border-line bg-raised/30 hover:border-signal/40"}`}>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-mono text-sm font-semibold">{n.name}</span>
                    <span className="font-mono text-xs text-muted">{n.size} products, {n.gaps ?? 0} gaps</span>
                  </span>
                  <StatusTag status={n.status} />
                </button>
              ))}
            </div>
          </fieldset>
        )}
        <div className="max-w-xs"><label className="label" htmlFor="count">how many ideas</label>
          <input id="count" type="range" min={1} max={8} value={count} onChange={(e) => setCount(Number(e.target.value))} className="w-full accent-[rgb(var(--signal))]" />
          <p className="num text-sm">{count} ideas</p></div>
        <ErrorNote message={error} />
        <button className="btn-primary px-5 py-2.5" disabled={busy}>{busy ? "Starting…" : "Find ideas"}</button>
      </form>
    </>
  );
}

export function StatusTag({ status }: { status: string }) {
  const t = status === "rising" ? "border-go/50 text-go" : status === "saturated" ? "border-nogo/50 text-nogo" : "border-line text-muted";
  const g = status === "rising" ? "↗" : status === "saturated" ? "■" : "→";
  return <span className={`shrink-0 rounded-tight border px-1.5 py-0.5 font-mono text-[0.7rem] ${t}`}><span aria-hidden>{g} </span>{status}</span>;
}

/** One page for every run: live progress, questions, approvals, then the result. */
export function RunPage() {
  const { runId = "" } = useParams();
  const nav = useNavigate();
  const r = useRun(runId);
  const [busy, setBusy] = useState(false);
  const [challenge, setChallenge] = useState<{ dim: Dimension; claim: string } | null>(null);
  const run = r.run;
  const result = run?.result as (ValidateResult & Partial<DiscoverResult>) | undefined;
  const isDiscover = run?.kind === "discover";

  const followUp = async (fn: () => Promise<{ run_id: string }>) => {
    setBusy(true);
    try { nav(`/runs/${(await fn()).run_id}`); } catch (e) { alert((e as Error).message); } finally { setBusy(false); }
  };

  const title = isDiscover ? "Discovering ideas" : run?.kind === "whatif" ? "Applying a change" : run?.kind === "challenge" ? "Checking your challenge" : "Validating your idea";
  return (
    <>
      <PageTitle command={`gonogo run ${runId}`} title={title} />
      <div className="space-y-6">
        {r.question && <QuestionPrompt q={r.question} onAnswer={r.answer} />}
        {(!r.done || !result) && !run?.cache_hit && <LiveRun events={r.events} cost={r.cost} budget={r.budget} done={r.done} />}
        <ErrorNote message={r.error} />
        {run?.cache_hit && <p role="status" className="flex items-center gap-2 rounded-tight border border-string/40 bg-string/10 px-3 py-2 font-mono text-xs text-string">cache hit: same idea, same profile version and same rubric version. No new spend.</p>}

        {run?.status === "succeeded" && result?.verdict && !isDiscover && (
          <>
            {result.challenge && (
              <p role="status" className={`rounded-tight border px-4 py-3 text-sm ${result.challenge.decision === "removed" ? "border-pivot bg-pivot/10" : "border-go bg-go/10"}`}>
                Your challenge on <b>{DIMENSION_LABEL[result.challenge.dimension as Dimension]}</b>: the critic
                {result.challenge.decision === "removed" ? " removed the claim (its evidence did not back it) and lowered the score." : " defended the claim."} {result.challenge.reason}.
              </p>
            )}
            <VerdictCard verdict={Verdict.parse(result.verdict)} evidence={result.evidence} busy={busy}
              onWhatIf={run.idea_id ? (i) => followUp(() => api.whatif(run.idea_id!, i, result.verdict.version)) : undefined}
              onChallenge={run.idea_id ? (dim, claim) => setChallenge({ dim, claim }) : undefined} />
            {result.objections && result.objections.length > 0 && (
              <section className="panel p-5">
                <h2 className="text-base">What the skeptic argued</h2>
                <ul className="mt-2 space-y-2">
                  {result.objections.map((o) => (
                    <li key={o.claim} className="text-sm">
                      <span className={o.supported ? "font-semibold text-nogo" : "text-muted line-through"}>{o.claim}</span>
                      <span className="text-muted"> — {o.supported ? "kept: backed by evidence, score lowered" : `dropped: ${o.reason}`}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <p className="text-sm text-muted">
              Spent {usd(run.cost_usd)} of {usd(run.budget_usd)} in {(run.latency_ms / 1000).toFixed(1)} s.
              {result.evidence_source === "snapshot" && " Evidence came from the bundled data snapshot."}
              {run.idea_id && <> <Link className="btn-link" to={`/ideas/${run.idea_id}`}>See all versions</Link></>}
            </p>
            {result.notes?.map((n) => <p key={n} className="text-sm text-muted">{n}</p>)}
          </>
        )}

        {run?.status === "succeeded" && isDiscover && result?.ideas && (
          <section aria-labelledby="ideas-h">
            <h2 id="ideas-h" className="text-xl font-semibold">{result.ideas.length} ideas, best first</h2>
            <p className="text-sm text-muted">
              From the niches {(result.niches ?? []).join(", ")}. {result.rounds} debate round{result.rounds === 1 ? "" : "s"};
              {" "}{result.dropped?.length ?? 0} idea{result.dropped?.length === 1 ? "" : "s"} dropped by the skeptic with evidence.
            </p>
            <ol className="mt-4 space-y-3">
              {result.ideas.map((i, n) => {
                const tone = verdictTone[i.verdict.verdict];
                return (
                  <li key={i.title} className="panel grid animate-rise gap-4 p-5 transition-colors hover:border-signal/40 md:grid-cols-[3rem_1fr_auto]" style={{ animationDelay: `${n * 60}ms` }}>
                    <span className="num text-2xl font-bold text-muted">#{n + 1}</span>
                    <div>
                      <h3 className="text-lg font-semibold">{i.title}</h3>
                      <p className="mt-1 text-sm">{i.text}</p>
                      <p className="mt-1 font-mono text-xs text-muted">gap evidence: <span className="tok-str">{i.gap_evidence.join(", ")}</span>{i.related_name ? `. Related: ${i.related_name}` : ""}</p>
                      <p className="mt-1 text-sm text-muted">{i.reason}</p>
                    </div>
                    <div className="text-right">
                      <p className={`num text-2xl font-extrabold ${tone.text}`}>{verdictText[i.verdict.verdict]}</p>
                      {i.score != null && <p className="num text-sm text-muted">{i.score.toFixed(1)}/100</p>}
                      {i.idea_id && <Link className="btn-link text-sm" to={`/ideas/${i.idea_id}`}>Open verdict card</Link>}
                    </div>
                  </li>
                );
              })}
            </ol>
            {(result.dropped?.length ?? 0) > 0 && (
              <details className="panel mt-4 p-5">
                <summary className="cursor-pointer font-semibold">Ideas the skeptic defeated ({result.dropped!.length})</summary>
                <ul className="mt-3 space-y-2">
                  {result.dropped!.map((d) => (
                    <li key={d.title} className="text-sm">
                      <span className="text-muted line-through">{d.title}</span>
                      {d.objection && <span className="block text-nogo">{d.objection}</span>}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {result.debate?.some((r) => r.objections.some((o) => !o.supported)) && (
              <p className="mt-2 text-xs text-muted">
                Objections without evidence were discarded by the critic:{" "}
                {result.debate.flatMap((r) => r.objections.filter((o) => !o.supported)).length}.
              </p>
            )}
          </section>
        )}
        {run?.status === "failed" && <p className="text-sm">The run stopped. {run.error} <Link className="btn-link" to="/validate">Start again</Link></p>}
      </div>
      <ApprovalDialog approval={r.approval} onDecide={r.decide} />
      <ChallengeDialog open={!!challenge} dimension={challenge?.dim} claim={challenge?.claim ?? ""} busy={busy}
        onClose={() => setChallenge(null)}
        onSubmit={(claim) => run?.idea_id && challenge && followUp(() => api.challenge(run.idea_id!, challenge.dim, claim, result?.verdict.version))} />
    </>
  );
}
