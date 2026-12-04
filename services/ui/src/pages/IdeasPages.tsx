import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { DIMENSIONS, DIMENSION_LABEL, type Dimension, type Evidence } from "../api/types";
import { ChallengeDialog } from "../components/ChallengeDialog";
import { PageTitle, Skeleton } from "../components/Shell";
import { VerdictCard } from "../components/VerdictCard";
import { verdictText, verdictTone } from "../lib/format";

export function HistoryPage() {
  const nav = useNavigate();
  const { data: ideas, isLoading } = useQuery({ queryKey: ["ideas"], queryFn: api.ideas });
  const [picked, setPicked] = useState<string[]>([]);
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p.slice(-1), id]));
  if (isLoading) return <Skeleton lines={6} />;
  return (
    <>
      <PageTitle command="gonogo log --all" title="History" lead="Every idea you validated or discovered, with its latest verdict. Pick two to compare." />
      {!ideas?.length ? (
        <div className="panel p-8 text-center">
          <p className="font-mono text-lg font-semibold">No ideas yet</p>
          <p className="mt-1 text-muted">Validate your own idea or ask us to find some.</p>
          <div className="mt-4 flex justify-center gap-2"><Link className="btn-primary" to="/validate">Validate an idea</Link><Link className="btn-quiet" to="/discover">Discover ideas</Link></div>
        </div>
      ) : (
        <>
          <div className="mb-3 flex items-center justify-between">
            <p className="font-mono text-sm text-muted">{picked.length} of 2 selected</p>
            <button className="btn-primary" disabled={picked.length !== 2} onClick={() => nav(`/compare?a=${picked[0]}&b=${picked[1]}`)}>Compare selected</button>
          </div>
          <ul className="panel divide-y divide-line">
            {ideas.map((i) => (
              <li key={i.id} className="group flex items-center gap-4 px-5 py-3 transition-colors hover:bg-raised/50">
                <input type="checkbox" aria-label={`Select ${i.title} for comparison`} checked={picked.includes(i.id)} onChange={() => toggle(i.id)}
                       disabled={!i.verdict} className="h-4 w-4 accent-[rgb(var(--signal))]" />
                <div className="min-w-0 flex-1">
                  <Link to={`/ideas/${i.id}`} className="block truncate font-medium transition-colors hover:text-signal">{i.title}</Link>
                  <p className="font-mono text-xs text-muted">
                    <span className="tok-str">{i.id.slice(0, 12)}</span>{"  "}{i.source === "generated" ? "discovered" : "your idea"}{"  "}v{i.latest_version}{"  "}{new Date(i.created_at).toLocaleDateString()}
                  </p>
                </div>
                {i.verdict ? (
                  <div className="text-right">
                    <p className={`num font-extrabold ${verdictTone[i.verdict].text}`}>{verdictText[i.verdict]}</p>
                    {i.score != null && <p className="num text-xs text-muted">{i.score.toFixed(1)}{i.stability === "BORDERLINE" ? ", borderline" : ""}</p>}
                  </div>
                ) : <span className="text-sm text-muted">Running…</span>}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

export function IdeaPage() {
  const { ideaId = "" } = useParams();
  const nav = useNavigate();
  const { data: versions, isLoading } = useQuery({ queryKey: ["versions", ideaId], queryFn: () => api.versions(ideaId) });
  const [sel, setSel] = useState<number | null>(null);
  const [challenge, setChallenge] = useState<{ dim: Dimension; claim: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (isLoading || !versions) return <Skeleton lines={6} />;
  const withVerdict = versions.filter((v) => v.verdict);
  const current = versions.find((v) => v.version === sel) ?? withVerdict[withVerdict.length - 1] ?? versions[versions.length - 1];
  const evidence = ((current.verdict as unknown as { evidence?: Evidence[] })?.evidence ?? []) as Evidence[];
  const go = async (fn: () => Promise<{ run_id: string }>) => {
    setBusy(true); try { nav(`/runs/${(await fn()).run_id}`); } catch (e) { alert((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageTitle command={`gonogo show ${ideaId}`} title={current.text.split("\n")[0].slice(0, 90)} />
      <nav aria-label="Versions" className="mb-5 flex flex-wrap items-center gap-2">
        {versions.map((v) => (
          <button key={v.version} onClick={() => setSel(v.version)} aria-current={v.version === current.version}
                  className={`rounded-tight border px-3 py-1.5 font-mono text-xs transition-colors ${v.version === current.version ? "border-signal bg-signal/15 text-signal" : "border-line bg-surface hover:border-signal/40"}`}>
            v{v.version}{v.verdict ? `: ${verdictText[v.verdict.verdict]}` : ""}
          </button>
        ))}
      </nav>
      {current.change && <p className="mb-4 rounded-tight border border-line bg-raised/40 px-3 py-2 font-mono text-xs"><span className="text-go">+ </span>{current.change}</p>}
      {current.verdict ? (
        <VerdictCard verdict={current.verdict} evidence={evidence} busy={busy}
          onWhatIf={(i) => go(() => api.whatif(ideaId, i, current.version))}
          onChallenge={(dim, claim) => setChallenge({ dim, claim })} />
      ) : <p className="panel p-5 text-muted">This version has no verdict yet.</p>}
      <ChallengeDialog open={!!challenge} dimension={challenge?.dim} claim={challenge?.claim ?? ""} busy={busy}
        onClose={() => setChallenge(null)} onSubmit={(claim) => challenge && go(() => api.challenge(ideaId, challenge.dim, claim, current.version))} />
    </>
  );
}

export function ComparePage() {
  const [params] = useSearchParams();
  const a = params.get("a") ?? "", b = params.get("b") ?? "";
  const { data, error, isLoading } = useQuery({ queryKey: ["compare", a, b], queryFn: () => api.compare(a, b), enabled: !!a && !!b });
  if (isLoading) return <Skeleton lines={6} />;
  if (error || !data) return <p className="text-nogo">{(error as Error)?.message ?? "Pick two ideas from History."}</p>;
  const sides = [data.a, data.b] as const;
  return (
    <>
      <PageTitle command="gonogo diff" title="Compare two ideas" lead="Same six checks, side by side. The higher score on each row is marked." />
      <div className="panel overflow-x-auto">
        <table className="w-full min-w-[36rem] text-left">
          <caption className="sr-only">Comparison of two ideas on six dimensions</caption>
          <thead>
            <tr className="border-b border-line">
              <th className="p-4 text-sm font-medium text-muted">Check</th>
              {sides.map((s) => (
                <th key={s.idea_id} className="p-4 align-bottom">
                  <Link to={`/ideas/${s.idea_id}`} className="font-semibold hover:text-signal">{s.title}</Link>
                  <p className={`num text-2xl font-extrabold ${verdictTone[s.verdict as keyof typeof verdictTone].text}`}>
                    {verdictText[s.verdict as keyof typeof verdictText]}
                    {s.score != null && <span className="ml-2 text-base font-semibold text-muted">{s.score.toFixed(1)}</span>}
                  </p>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {DIMENSIONS.map((d) => (
              <tr key={d} className="border-b border-line last:border-0">
                <th scope="row" className="p-4 text-sm font-medium">{DIMENSION_LABEL[d]}</th>
                {(["a", "b"] as const).map((k) => {
                  const v = data[k].scores[d];
                  const win = data.better[d] === k;
                  return (
                    <td key={k} className="p-4">
                      <div className="flex items-center gap-3">
                        <span className={`num w-8 text-lg ${win ? "font-extrabold" : "text-muted"}`}>{v?.toFixed(1) ?? "—"}</span>
                        <span className="h-2 flex-1 rounded-[2px] bg-raised"><span className={`block h-2 origin-left animate-fill rounded-[2px] ${win ? "bg-signal" : "bg-muted/40"}`} style={{ width: `${((v ?? 0) / 5) * 100}%` }} /></span>
                        {win && <span className="sr-only">higher</span>}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
