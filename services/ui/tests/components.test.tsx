import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { RunEvent, Verdict } from "../src/api/types";
import { ApprovalDialog, LiveRun, QuestionPrompt } from "../src/components/LiveRun";
import { VerdictCard } from "../src/components/VerdictCard";
import { reducer, type RunState } from "../src/lib/useRun";

const dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"] as const;
const scores = [3.5, 2.0, 3.0, 4.0, 3.5, 4.5];

function verdict(over: Partial<Verdict> = {}): Verdict {
  return {
    idea_id: "idea_1", version: 1, run_id: "r", verdict: "GO", stability: "BORDERLINE", score: 70.5, confidence: 0.74,
    gates: { evidence: "pass", feasibility: "pass", risk: "pass", duplicate: "pass" }, gate_reasons: {},
    weights: { demand_pain: 15, competition: 15, differentiation: 15, feasibility: 25, risk: 10, learning: 20 },
    thresholds: { T_go: 70, T_no: 50, floor: 1.5 },
    scores: dims.map((d, i) => ({ dimension: d, score: scores[i], confidence: 0.7, evidence_ids: [`card_a${i}#c0`],
      reason: `reason ${d}`, rubric_version: `${d}@r1`, model: "m", abstained: false })),
    weakest_dimension: "competition", reason: "Score 70.5 ≥ 70",
    missing: [],
    what_would_make_go: [{ change: "Raise competition from 2 to 3", dimension: "competition", from_score: 2, to_score: 3,
      delta: 1, new_score: 73.5, new_verdict: "GO", stable: true }],
    sensitivity: { runs: 14, flipped: 1, flips: [{ label: "feasibility weight -20% (25→20)", score: 69.87, verdict: "PIVOT" }] },
    versions: { engine: "m11@v1", rubrics: "r1", profile_weights: "w1" },
    ...over,
  };
}

describe("VerdictCard (U6)", () => {
  it("shows verdict, score, confidence, stability, gates and six weighted checks", () => {
    render(<VerdictCard verdict={verdict()} />);
    expect(screen.getByTestId("verdict-word")).toHaveTextContent("GO");
    expect(screen.getByText("70.5")).toBeInTheDocument();
    expect(screen.getByText("74%")).toBeInTheDocument();
    expect(screen.getByText("Borderline")).toBeInTheDocument();
    expect(within(screen.getByTestId("gates")).getAllByRole("listitem")).toHaveLength(4);
    for (const d of dims) expect(screen.getByTestId(`dim-${d}`)).toBeInTheDocument();
    expect(within(screen.getByTestId("dim-feasibility")).getByText(/weight 25/)).toBeInTheDocument();
    expect(screen.getByText("weakest")).toBeInTheDocument();
    expect(screen.getByText(/It changed 1 time/)).toBeInTheDocument();
    expect(screen.getByText(/not by a language model/)).toBeInTheDocument();
  });

  it("opens the evidence behind a score", async () => {
    const ev = [{ evidence_id: "card_a0#c0", card_id: "card_a0", quote: "Planning is tedious", source: "hackernews", url: "https://x", name: "Thread" }];
    render(<VerdictCard verdict={verdict()} evidence={ev} />);
    await userEvent.click(within(screen.getByTestId("dim-demand_pain")).getByRole("button", { name: "1 source" }));
    expect(await screen.findByText(/Planning is tedious/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open source" })).toHaveAttribute("href", "https://x");
  });

  it("applies a what-if as the next version (U7) and challenges a claim (U8)", async () => {
    const onWhatIf = vi.fn();
    const onChallenge = vi.fn();
    render(<VerdictCard verdict={verdict()} onWhatIf={onWhatIf} onChallenge={onChallenge} />);
    await userEvent.click(screen.getByRole("button", { name: "Apply as version 2" }));
    expect(onWhatIf).toHaveBeenCalledWith(0);
    await userEvent.click(within(screen.getByTestId("dim-risk")).getByRole("button", { name: "Challenge" }));
    expect(onChallenge).toHaveBeenCalledWith("risk", "reason risk");
  });

  it("explains INSUFFICIENT EVIDENCE without showing a guessed score (U10)", () => {
    render(<VerdictCard verdict={verdict({ verdict: "INSUFFICIENT_EVIDENCE", score: null, stability: "STABLE",
      missing: ["only 2 independent source(s); need at least 3"],
      gates: { evidence: "fail", feasibility: "skipped", risk: "skipped", duplicate: "skipped" },
      sensitivity: { runs: 0, flipped: 0, flips: [] } })} />);
    expect(screen.getByTestId("verdict-word")).toHaveTextContent("Not enough evidence");
    expect(screen.getByText("What's missing")).toBeInTheDocument();
    expect(screen.getByText(/need at least 3/)).toBeInTheDocument();
    expect(screen.queryByText("/100")).not.toBeInTheDocument();
  });

  it("marks a score below the floor", () => {
    const v = verdict({ verdict: "PIVOT" });
    v.scores[4] = { ...v.scores[4], score: 1.0 };
    render(<VerdictCard verdict={v} />);
    expect(within(screen.getByTestId("dim-risk")).getByRole("meter")).toHaveAttribute("aria-valuenow", "1");
  });
});

describe("Live run (U3, U4, U5)", () => {
  const events: RunEvent[] = [
    { type: "run_started", data: { cost_usd: 0, budget_usd: 0.05 }, id: "1" },
    { type: "agent_started", agent: "validate:scoring", data: {}, id: "2" },
    { type: "llm_call", agent: "demand_scorer", data: { model: "rubric-baseline@v1", latency_ms: 12, cost_usd: 0.0005 }, id: "3" },
    { type: "cost_update", data: { cost_usd: 0.0005, budget_usd: 0.05 }, id: "4" },
  ];

  it("shows the running agent, the parallel scorers and spend", () => {
    render(<LiveRun events={events} cost={0.0005} budget={0.05} done={false} />);
    expect(screen.getByText(/Now: Scoring/)).toBeInTheDocument();
    expect(screen.getByLabelText("Parallel scorers")).toHaveTextContent("Demand scorer");
    expect(screen.getByLabelText(/Spent \$0.0005 of \$0.050/)).toBeInTheDocument();
    expect(within(screen.getByTestId("timeline")).getByText(/rubric-baseline/)).toBeInTheDocument();
  });

  it("reducer tracks cost, questions, approvals and de-duplicates events", () => {
    const s0: RunState = { events: [], cost: 0, budget: 0, question: null, approval: null, done: false, run: null, error: null };
    let s = events.reduce((acc, e) => reducer(acc, { type: "event", e }), s0);
    s = reducer(s, { type: "event", e: events[3] });
    expect(s.events).toHaveLength(4);
    expect(s.cost).toBe(0.0005);
    s = reducer(s, { type: "event", e: { type: "approval_required", data: { estimated_cost_usd: 0.03, message: "m" }, id: "9" } });
    expect(s.approval?.estimated_cost_usd).toBe(0.03);
    s = reducer(s, { type: "event", e: { type: "done", data: {}, id: "10" } });
    expect(s.done).toBe(true);
  });

  it("approval dialog states the cost and waits for a decision", async () => {
    const onDecide = vi.fn().mockResolvedValue(undefined);
    render(<ApprovalDialog approval={{ action: "deep_search", estimated_cost_usd: 0.03, cost_usd: 0.004, budget_usd: 0.01, message: "Evidence is thin." }} onDecide={onDecide} />);
    expect(screen.getByText("Evidence is thin.")).toBeInTheDocument();
    expect(screen.getByText("$0.030")).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeInTheDocument(); // cannot be dismissed without choosing
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(onDecide).toHaveBeenCalledWith(false);
  });

  it("question prompt explains why it asks and sends an answer", async () => {
    const onAnswer = vi.fn().mockResolvedValue(undefined);
    render(<QuestionPrompt q={{ question_id: "q_hours", text: "How many hours?", why: "It decides fit.", options: [60, 100, 160] }} onAnswer={onAnswer} />);
    expect(screen.getByText(/Why we ask: It decides fit./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "100 hours" }));
    expect(onAnswer).toHaveBeenCalledWith("100 hours");
  });
});
