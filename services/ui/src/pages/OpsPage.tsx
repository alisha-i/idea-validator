import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { BarChart, StackBar } from "../components/Charts";
import { PageTitle, Skeleton } from "../components/Shell";
import { usd } from "../lib/format";

/** AgenticOps view of YOUR runs: cost per verdict, latency, cache, scorer backends and fallbacks, approvals, injections.
 *  System-wide dashboards (all users, per-agent latency from traces) are in Grafana (M13). */
export function OpsPage() {
  const { data, isLoading, error, dataUpdatedAt, refetch, isFetching } = useQuery({ queryKey: ["ops"], queryFn: api.ops, refetchInterval: 30_000 });
  if (isLoading) return <><PageTitle command="gonogo ops" title="Ops" /><Skeleton lines={8} /></>;
  if (error || !data) return <p className="panel p-5 font-mono text-sm text-nogo">{(error as Error)?.message ?? "No data"}</p>;

  const verdictParts = [
    { key: "GO", label: "GO", value: data.verdicts.GO ?? 0, color: "bg-go" },
    { key: "PIVOT", label: "PIVOT", value: data.verdicts.PIVOT ?? 0, color: "bg-pivot" },
    { key: "NO-GO", label: "NO-GO", value: data.verdicts["NO-GO"] ?? 0, color: "bg-nogo" },
    { key: "IE", label: "not enough evidence", value: data.verdicts.INSUFFICIENT_EVIDENCE ?? 0, color: "hatch bg-unknown/40" },
  ];
  const backendParts = [
    { key: "ft", label: "fine-tuned model", value: data.scorer_backends["fine-tuned"] ?? 0, color: "bg-s1" },
    { key: "hosted", label: "hosted fallback", value: data.scorer_backends.hosted ?? 0, color: "bg-s2" },
    { key: "base", label: "rubric baseline", value: data.scorer_backends["rubric baseline"] ?? 0, color: "bg-s3" },
  ];
  const tiles: { label: string; value: string; note: string }[] = [
    { label: "cost per verdict", value: usd(data.cost.per_verdict_usd), note: `${usd(data.cost.total_usd)} spent in total` },
    { label: "cache hit rate", value: `${Math.round(data.cache.rate * 100)}%`, note: `${data.cache.hits} verdicts reused, no new spend` },
    { label: "scorer fallbacks", value: data.fallback_rate == null ? "—" : `${Math.round(data.fallback_rate * 100)}%`, note: "scores not from the fine-tuned model" },
    { label: "approvals", value: `${data.approvals.approved ?? 0} / ${data.approvals.declined ?? 0}`, note: "approved / declined deep searches" },
    { label: "blocked injections", value: String(data.blocked_injections), note: "instructions removed from fetched pages" },
    { label: "runs", value: String(data.runs.total), note: Object.entries(data.runs.by_status).map(([k, v]) => `${v} ${k}`).join(", ") || "none yet" },
  ];

  return (
    <>
      <PageTitle command="gonogo ops --watch" title="Ops" lead="What your runs cost, how fast they were, and which scoring backend produced each score. Refreshes every 30 seconds." />
      <div className="mb-4 flex items-center gap-3 font-mono text-xs text-muted">
        <span className={`h-1.5 w-1.5 rounded-full ${isFetching ? "animate-pulse bg-signal" : "bg-go"}`} aria-hidden />
        updated {new Date(dataUpdatedAt).toLocaleTimeString()}
        <button className="btn-link" onClick={() => refetch()}>refresh now</button>
      </div>

      {data.runs.total === 0 ? (
        <div className="panel p-6">
          <p className="font-mono font-semibold">No runs yet</p>
          <p className="mt-1 text-sm text-muted">Validate an idea and its cost, latency and scoring backends show up here.</p>
          <Link className="btn-primary mt-4" to="/validate">Validate an idea</Link>
        </div>
      ) : (
        <div className="space-y-5">
          <ul className="grid grid-cols-2 gap-px overflow-hidden rounded-soft border border-line bg-line md:grid-cols-3">
            {tiles.map((t, i) => (
              <li key={t.label} className="animate-rise bg-surface p-5" style={{ animationDelay: `${i * 40}ms` }}>
                <p className="font-mono text-xs text-muted">{t.label}</p>
                <p className="num mt-1 text-3xl font-bold">{t.value}</p>
                <p className="mt-1 text-xs text-muted">{t.note}</p>
              </li>
            ))}
          </ul>

          <section className="panel p-5">
            <h2 className="text-sm">Runs per day, last 14 days</h2>
            <div className="mt-4">
              <BarChart title="Runs per day" data={data.daily.map((d) => ({ label: d.day.slice(5), value: d.runs, tip: `${d.runs} runs, ${usd(d.cost_usd)}` }))} />
            </div>
          </section>

          <div className="grid gap-5 md:grid-cols-2">
            <section className="panel p-5">
              <h2 className="text-sm">Verdicts</h2>
              <div className="mt-4"><StackBar title="Verdict distribution" parts={verdictParts} /></div>
              <p className="mt-4 font-mono text-xs text-muted">{data.stability.BORDERLINE ?? 0} borderline, {data.stability.STABLE ?? 0} stable</p>
            </section>
            <section className="panel p-5">
              <h2 className="text-sm">Who produced each score</h2>
              <div className="mt-4"><StackBar title="Scoring backends" parts={backendParts} empty="No scores yet" /></div>
              <p className="mt-4 text-xs text-muted">Order of attempts: fine-tuned model, then the hosted model, then the rubric baseline.</p>
            </section>
          </div>

          <section className="panel overflow-hidden">
            <h2 className="border-b border-line px-5 py-3 text-sm">Latency by run type</h2>
            <table className="w-full text-left font-mono text-sm">
              <thead className="bg-raised/50 text-xs text-muted"><tr><th className="px-5 py-2 font-normal">run type</th><th className="px-5 py-2 text-right font-normal">median</th><th className="px-5 py-2 text-right font-normal">95th percentile</th></tr></thead>
              <tbody>
                {Object.entries(data.latency_ms).map(([k, v]) => (
                  <tr key={k} className="border-t border-line">
                    <td className="px-5 py-2">{k}</td>
                    <td className="num px-5 py-2 text-right">{v.p50 != null ? `${(v.p50 / 1000).toFixed(1)} s` : "—"}</td>
                    <td className="num px-5 py-2 text-right">{v.p95 != null ? `${(v.p95 / 1000).toFixed(1)} s` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </>
  );
}
