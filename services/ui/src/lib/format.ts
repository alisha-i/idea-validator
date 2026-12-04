import type { VerdictLabel } from "../api/types";

export const verdictText: Record<VerdictLabel, string> = {
  GO: "GO",
  PIVOT: "PIVOT",
  "NO-GO": "NO-GO",
  INSUFFICIENT_EVIDENCE: "Not enough evidence",
};

export const verdictTone: Record<VerdictLabel, { text: string; bg: string; border: string; fill: string }> = {
  GO: { text: "text-go", bg: "bg-go/10", border: "border-go", fill: "bg-go" },
  PIVOT: { text: "text-pivot", bg: "bg-pivot/10", border: "border-pivot", fill: "bg-pivot" },
  "NO-GO": { text: "text-nogo", bg: "bg-nogo/10", border: "border-nogo", fill: "bg-nogo" },
  INSUFFICIENT_EVIDENCE: { text: "text-unknown", bg: "hatch", border: "border-unknown", fill: "bg-unknown" },
};

export const verdictMeaning: Record<VerdictLabel, string> = {
  GO: "The evidence supports building this, for you, now.",
  PIVOT: "Promising, but one part needs to change first.",
  "NO-GO": "Not a good fit as it stands.",
  INSUFFICIENT_EVIDENCE: "We don't have enough evidence to judge, so we won't guess.",
};

export const usd = (n: number | undefined | null) =>
  n == null ? "—" : n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(3)}`;

export const pct = (n: number | undefined | null) => (n == null ? "—" : `${Math.round(n * 100)}%`);

export const sourceName = (s: string) =>
  ({ hackernews: "Hacker News", github: "GitHub", reddit: "Reddit", producthunt: "Product Hunt", yc: "YC" } as Record<string, string>)[s] ?? s;

export const agentName = (a?: string | null) => {
  if (!a) return "System";
  const base = a.split(":").pop()!;
  const map: Record<string, string> = {
    demand_scorer: "Demand scorer", competition_scorer: "Competition scorer", feasibility_scorer: "Feasibility scorer",
    risk_scorer: "Risk scorer", verdict_engine: "Verdict engine", critic: "Critic", skeptic: "Skeptic",
    retriever: "Evidence search", scouts: "Deep search", intake: "Intake", orchestrator: "Orchestrator",
    ideator: "Ideator", gap_analyst: "Gap analyst", niche_analyst: "Niche analyst",
    evidence: "Evidence", scoring: "Scoring", verdict: "Verdict", challenge: "Challenge", stability: "Stability check",
    card: "Verdict card", clarify: "Clarifying question", approval: "Waiting for approval", deep_search: "Deep search",
    niches: "Picking niches", ideate: "Ideator", gaps: "Gap analyst", validate: "Validating survivors",
    result: "Ranking", approval_required: "Approval",
  };
  return map[base] ?? base.replace(/_/g, " ");
};
