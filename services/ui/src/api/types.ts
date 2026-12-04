// API contracts mirrored from libs/contracts (Pydantic) — validated at runtime with zod in client.ts.
import { z } from "zod";

export const DIMENSIONS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"] as const;
export type Dimension = (typeof DIMENSIONS)[number];
export const DIMENSION_LABEL: Record<Dimension, string> = {
  demand_pain: "Demand and pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility for you",
  risk: "Risk",
  learning: "Learning and portfolio value",
};
export const DIMENSION_QUESTION: Record<Dimension, string> = {
  demand_pain: "Do many people have this problem, often?",
  competition: "Is there room to enter?",
  differentiation: "Is there a gap others don't fill?",
  feasibility: "Does it fit your hours, skills and compute?",
  risk: "Any legal, privacy or platform risk?",
  learning: "Will it teach you things that show on a CV?",
};

export const VerdictLabel = z.enum(["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]);
export type VerdictLabel = z.infer<typeof VerdictLabel>;

export const DimensionScore = z.object({
  dimension: z.enum(DIMENSIONS),
  score: z.number(),
  confidence: z.number(),
  evidence_ids: z.array(z.string()).default([]),
  reason: z.string().default(""),
  rubric_version: z.string().default(""),
  model: z.string().default(""),
  abstained: z.boolean().default(false),
  features: z.record(z.any()).optional(),
});
export type DimensionScore = z.infer<typeof DimensionScore>;

export const WhatIf = z.object({
  change: z.string(),
  dimension: z.string().nullable().optional(),
  from_score: z.number().nullable().optional(),
  to_score: z.number().nullable().optional(),
  delta: z.number().default(0),
  new_score: z.number().nullable().optional(),
  new_verdict: VerdictLabel,
  stable: z.boolean().default(true),
});
export type WhatIf = z.infer<typeof WhatIf>;

export const Verdict = z.object({
  idea_id: z.string(),
  version: z.number(),
  run_id: z.string().default(""),
  verdict: VerdictLabel,
  stability: z.enum(["STABLE", "BORDERLINE"]).default("STABLE"),
  score: z.number().nullable().optional(),
  confidence: z.number().default(0),
  gates: z.record(z.enum(["pass", "fail", "skipped"])).default({}),
  gate_reasons: z.record(z.string()).default({}),
  weights: z.record(z.number()).default({}),
  thresholds: z.object({ T_go: z.number(), T_no: z.number(), floor: z.number() }).partial().default({}),
  scores: z.array(DimensionScore).default([]),
  weakest_dimension: z.string().nullable().optional(),
  reason: z.string().default(""),
  missing: z.array(z.string()).default([]),
  what_would_make_go: z.array(WhatIf).default([]),
  sensitivity: z.object({
    runs: z.number().default(0),
    flipped: z.number().default(0),
    flips: z.array(z.object({ label: z.string(), score: z.number(), verdict: VerdictLabel })).default([]),
  }).default({ runs: 0, flipped: 0, flips: [] }),
  versions: z.record(z.string()).default({}),
});
export type Verdict = z.infer<typeof Verdict>;

export type Evidence = {
  evidence_id: string; card_id: string; quote: string; source: string; url: string; name?: string; summary?: string;
};

export type ValidateResult = {
  verdict: Verdict;
  evidence: Evidence[];
  evidence_source?: string;
  features?: Record<string, unknown>;
  objections?: { dimension: string; claim: string; supported: boolean; reason: string; evidence_ids?: string[] }[];
  challenge?: { dimension: string; claim: string; decision: "defended" | "removed"; reason: string } | null;
  qa?: { q: string; a: string | null }[];
  notes?: string[];
  budget?: { cost_usd: number; budget_usd: number };
  cache_hit?: boolean;
};

export type DiscoverIdea = {
  title: string; text: string; niche: string; gap_evidence: string[]; related_name?: string;
  verdict: Verdict; reason: string; score?: number | null; idea_id?: string;
};
export type DebateRound = {
  round: number;
  dropped: string[];
  objections: { dimension: string; claim: string; supported: boolean; reason: string; title?: string }[];
};
export type DiscoverResult = {
  ideas: DiscoverIdea[]; niches: string[]; rounds: number; mode?: "agents" | "baseline";
  dropped: { title: string; objection?: string | null }[]; debate?: DebateRound[];
};

export type Run = {
  run_id: string; kind: string; status: string; idea_id?: string | null; cost_usd: number; budget_usd: number;
  latency_ms: number; cache_hit: boolean; result?: Record<string, unknown> | null; error?: string | null;
};

export type Profile = {
  skills: string[]; hours_per_week: number; weeks_available: number; team_size: number;
  compute: "laptop" | "free_gpu" | "paid"; goal: "startup" | "portfolio" | "course_project"; interests: string[];
  profile_version?: number; available_hours?: number;
};

export type User = { id: string; email: string; name: string };

export type IdeaSummary = {
  id: string; title: string; source: string; created_at: string; latest_version: number;
  verdict?: VerdictLabel | null; stability?: string | null; score?: number | null;
};
export type IdeaVersion = { version: number; text: string; change: string; created_at: string; verdict?: Verdict | null };

export type RunEvent = { type: string; agent?: string | null; data: Record<string, any>; ts?: string; id?: string };

export type Niche = {
  id: string; name: string; description?: string; size: number; status: "rising" | "flat" | "saturated" | string;
  growth?: number; trend_slope?: number; competition?: number; keywords: string[]; gaps?: number; interest_match?: number;
};
export type NicheDetail = Niche & {
  series: { month: string; launches: number; mentions: number }[];
  gaps: { id: string; title: string; evidence_ids: string[]; strength: number; mentions: number; products: string[] }[];
  examples: { id: string; name: string; summary: string; url: string; stars?: number | null }[];
};

export type OpsSummary = {
  runs: { total: number; by_status: Record<string, number>; by_kind: Record<string, number> };
  verdicts: Record<string, number>;
  stability: Record<string, number>;
  cost: { total_usd: number; per_verdict_usd: number; budget_per_run_usd: number };
  cache: { hits: number; rate: number };
  latency_ms: Record<string, { p50: number | null; p95: number | null }>;
  scorer_backends: Record<string, number>;
  fallback_rate: number | null;
  approvals: Record<string, number>;
  blocked_injections: number;
  daily: { day: string; runs: number; cost_usd: number }[];
  generated_at: string;
};
