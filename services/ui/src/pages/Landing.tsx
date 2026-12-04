import { useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { Verdict } from "../api/types";
import { Brand, ThemeToggle } from "../components/Shell";
import { VerdictCard } from "../components/VerdictCard";
import { useAuth } from "../lib/auth";

// The worked example from the project brief, rendered by the real card component.
const sample: Verdict = {
  idea_id: "sample", version: 1, run_id: "", verdict: "GO", stability: "BORDERLINE", score: 70.5, confidence: 0.74,
  gates: { evidence: "pass", feasibility: "pass", risk: "pass", duplicate: "pass" }, gate_reasons: {},
  weights: { demand_pain: 15, competition: 15, differentiation: 15, feasibility: 25, risk: 10, learning: 20 },
  thresholds: { T_go: 70, T_no: 50, floor: 1.5 },
  scores: ([["demand_pain", 3.5, 0.7], ["competition", 2.0, 0.65], ["differentiation", 3.0, 0.7], ["feasibility", 4.0, 0.8],
    ["risk", 3.5, 0.75], ["learning", 4.5, 0.6]] as const).map(([d, s, c]) => ({
    dimension: d, score: s, confidence: c, evidence_ids: [], reason: "", rubric_version: "", model: "", abstained: false })),
  weakest_dimension: "competition", reason: "",
  missing: [], what_would_make_go: [], versions: { engine: "m11@v1", rubrics: "r1", profile_weights: "w1" },
  sensitivity: { runs: 14, flipped: 1, flips: [{ label: "feasibility weight -20% (25→20)", score: 69.87, verdict: "PIVOT" }] },
};

type Line = { kind: "cmd" | "out" | "ok" | "warn" | "result"; text: string; tag?: string };
const SESSION: Line[] = [
  { kind: "cmd", text: 'validate "a revision planner that turns a syllabus into a study schedule" --goal portfolio' },
  { kind: "out", tag: "evidence", text: "11 sources on 3 platforms: Hacker News, GitHub, Reddit" },
  { kind: "out", tag: "scorers", text: "demand 3.5  competition 2.0  differentiation 3.0" },
  { kind: "out", tag: "", text: "feasibility 4.0  risk 3.5  learning 4.5" },
  { kind: "ok", tag: "gates", text: "evidence ✓  feasibility ✓  risk ✓  duplicate ✓" },
  { kind: "out", tag: "engine", text: "weighted score 70.5, threshold for GO is 70" },
  { kind: "warn", tag: "stability", text: "1 of 14 re-runs flips it to PIVOT, so it is borderline" },
  { kind: "result", text: "GO, borderline. Raise competition to 3.0 for a stable GO." },
];

function Terminal() {
  const reduce = useReducedMotion();
  const [shown, setShown] = useState(reduce ? SESSION.length : 0);
  useEffect(() => {
    if (reduce || shown >= SESSION.length) return;
    const t = setTimeout(() => setShown((n) => n + 1), shown === 0 ? 500 : 420);
    return () => clearTimeout(t);
  }, [shown, reduce]);
  return (
    <div className="panel overflow-hidden shadow-[0_40px_80px_-50px_rgb(var(--signal)/0.6)]" aria-label="Example run in the terminal">
      <div className="flex items-center gap-2 border-b border-line bg-raised/60 px-4 py-2.5 font-mono text-xs text-muted">
        <span className="flex gap-1.5" aria-hidden><i className="h-2.5 w-2.5 rounded-full bg-nogo/70" /><i className="h-2.5 w-2.5 rounded-full bg-pivot/70" /><i className="h-2.5 w-2.5 rounded-full bg-go/70" /></span>
        <span className="ml-2">gonogo — zsh</span>
      </div>
      <ol className="min-h-[19rem] space-y-1.5 p-5 font-mono text-[0.8rem] leading-relaxed">
        {SESSION.slice(0, shown).map((l, i) => (
          <li key={i} className="animate-rise">
            {l.kind === "cmd" ? (
              <span><span className="text-go">❯</span> <span className="text-signal">gonogo</span> <span className="tok-str">{l.text}</span></span>
            ) : l.kind === "result" ? (
              <span className="mt-2 block border-t border-dashed border-line pt-2 font-semibold text-go">{l.text}</span>
            ) : (
              <span className="grid grid-cols-[6.5rem_1fr] gap-2">
                <span className="text-muted">{l.tag}</span>
                <span className={l.kind === "ok" ? "text-go" : l.kind === "warn" ? "text-pivot" : "text-ink"}>{l.text}</span>
              </span>
            )}
          </li>
        ))}
        <li><span className="caret" aria-hidden /></li>
      </ol>
    </div>
  );
}

const STAGES = [
  ["Find evidence", "Search the collected products, launches and complaints. If the evidence is thin, we ask before spending more."],
  ["Score six questions", "Four scorers work in parallel. Every score cites its evidence, or the scorer abstains."],
  ["Apply fixed rules", "Gates first, then a weighted score from your goal. No language model decides the verdict."],
  ["Test the verdict", "A skeptic argues back, a critic keeps only objections with evidence, and 14 re-runs check stability."],
];

export function Landing() {
  const { user } = useAuth();
  return (
    <div className="grid-bg min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
        <Brand />
        <div className="flex items-center gap-2">
          <ThemeToggle />
          {user ? <Link className="btn-primary" to="/validate">Open the app</Link>
                : <><Link className="btn-quiet" to="/login">Log in</Link><Link className="btn-primary" to="/register">Create account</Link></>}
        </div>
      </header>

      <section className="mx-auto grid max-w-6xl items-center gap-12 px-5 pb-16 pt-10 lg:grid-cols-[1fr_1.15fr] lg:pt-20">
        <div>
          <h1 className="text-5xl leading-[1.02] md:text-6xl">
            Should you<br />build it?<span className="caret" aria-hidden />
          </h1>
          <p className="mt-6 max-w-prose text-lg">
            Bring a project idea, or ask for one. We check it against real products and complaints from Hacker News,
            GitHub and Reddit, score it on six questions, and return GO, PIVOT or NO-GO with every claim linked to its source.
          </p>
          <p className="mt-3 max-w-prose text-muted">
            The same idea can be a GO for a team with 200 free hours and a NO-GO for a solo student with 20. Your profile decides.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link className="btn-primary px-5 py-2.5" to={user ? "/validate" : "/register"}>Validate my idea</Link>
            <Link className="btn-quiet px-5 py-2.5" to={user ? "/discover" : "/register"}>Find ideas for me</Link>
          </div>
        </div>
        <Terminal />
      </section>

      <section className="border-y border-line bg-surface/80">
        <div className="mx-auto max-w-6xl px-5 py-14">
          <h2 className="text-xl">How a verdict is made</h2>
          <ol className="mt-8 grid gap-px overflow-hidden rounded-soft border border-line bg-line md:grid-cols-4">
            {STAGES.map(([t, d], i) => (
              <li key={t} className="bg-surface p-5">
                <span className="font-mono text-xs text-signal">stage {i + 1} of 4</span>
                <h3 className="mt-2 text-base">{t}</h3>
                <p className="mt-2 text-sm text-muted">{d}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-5 py-16" aria-label="Example verdict card">
        <h2 className="text-xl">What you get back</h2>
        <p className="mt-2 max-w-prose text-muted">The worked case from the course brief, drawn by the same card the app uses. One weight change flips it, so it is marked borderline.</p>
        <div className="mt-6"><VerdictCard verdict={sample} compact /></div>
      </section>
      <footer className="mx-auto max-w-6xl px-5 py-8 font-mono text-xs text-muted">
        Decision support, not a prediction of success. Built for CS4032 Software Construction and Development.
      </footer>
    </div>
  );
}
