import { useEffect, useReducer } from "react";
import { api, streamRun } from "../api/client";
import type { Run, RunEvent } from "../api/types";

export type Question = { question_id: string; text: string; why?: string; options?: number[]; kind?: string };
export type Approval = { action: string; estimated_cost_usd: number; cost_usd: number; budget_usd: number; message: string };

export type RunState = {
  events: RunEvent[];
  cost: number;
  budget: number;
  question: Question | null;
  approval: Approval | null;
  done: boolean;
  run: Run | null;
  error: string | null;
};

type Action =
  | { type: "event"; e: RunEvent }
  | { type: "run"; run: Run }
  | { type: "clearQuestion" }
  | { type: "clearApproval" }
  | { type: "error"; message: string };

const initial: RunState = { events: [], cost: 0, budget: 0, question: null, approval: null, done: false, run: null, error: null };

export function reducer(s: RunState, a: Action): RunState {
  switch (a.type) {
    case "event": {
      const e = a.e;
      if (e.id && s.events.some((x) => x.id === e.id)) return s; // de-duplicate on reconnect
      const next = { ...s, events: [...s.events, e] };
      if (e.type === "cost_update" || e.type === "run_started") {
        next.cost = e.data.cost_usd ?? next.cost;
        next.budget = e.data.budget_usd ?? next.budget;
      }
      if (e.type === "question") next.question = e.data as Question;
      if (e.type === "approval_required") next.approval = e.data as Approval;
      if (e.type === "error") next.error = e.data.message;
      if (e.type === "done") next.done = true;
      return next;
    }
    case "run":
      return { ...s, run: a.run, done: s.done || ["succeeded", "failed", "cancelled"].includes(a.run.status),
               cost: a.run.cost_usd || s.cost, budget: a.run.budget_usd || s.budget, error: a.run.error ?? s.error };
    case "clearQuestion":
      return { ...s, question: null };
    case "clearApproval":
      return { ...s, approval: null };
    case "error":
      return { ...s, error: a.message };
  }
}

/** Follows one run: live events over SSE, then the final run record. */
export function useRun(runId: string | null) {
  const [state, dispatch] = useReducer(reducer, initial);

  useEffect(() => {
    if (!runId) return;
    const ctrl = new AbortController();
    let finished = false;
    const loadFinal = async () => {
      if (finished) return;
      finished = true;
      try { dispatch({ type: "run", run: await api.run(runId) }); }
      catch (e) { dispatch({ type: "error", message: (e as Error).message }); }
    };
    // a cached result may already be complete before the stream opens
    api.run(runId).then((run) => {
      dispatch({ type: "run", run });
      if (["succeeded", "failed", "cancelled"].includes(run.status)) { finished = true; ctrl.abort(); }
    }).catch(() => undefined);
    streamRun(runId, (e) => {
      dispatch({ type: "event", e });
      if (e.type === "done") { ctrl.abort(); void loadFinal(); }
    }, ctrl.signal).catch(() => undefined);
    return () => ctrl.abort();
  }, [runId]);

  return {
    ...state,
    answer: async (value: string) => {
      if (!runId || !state.question) return;
      await api.answer(runId, state.question.question_id, value);
      dispatch({ type: "clearQuestion" });
    },
    decide: async (approve: boolean) => {
      if (!runId) return;
      await api.approve(runId, approve);
      dispatch({ type: "clearApproval" });
    },
  };
}
