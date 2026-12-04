import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import type { OpsSummary } from "../src/api/types";
import { StackBar } from "../src/components/Charts";
import { CommandPalette } from "../src/components/CommandPalette";
import { AuthProvider } from "../src/lib/auth";
import { OpsPage } from "../src/pages/OpsPage";

const ops: OpsSummary = {
  runs: { total: 4, by_status: { succeeded: 4 }, by_kind: { validate: 3, discover: 1 } },
  verdicts: { GO: 1, PIVOT: 2, "NO-GO": 1 }, stability: { STABLE: 3, BORDERLINE: 1 },
  cost: { total_usd: 0.02, per_verdict_usd: 0.005, budget_per_run_usd: 0.05 },
  cache: { hits: 1, rate: 0.25 }, latency_ms: { validate: { p50: 1200, p95: 2400 } },
  scorer_backends: { "fine-tuned": 12, hosted: 6, "rubric baseline": 6 }, fallback_rate: 0.5,
  approvals: { approved: 2, declined: 1 }, blocked_injections: 1,
  daily: [{ day: "2026-11-27", runs: 1, cost_usd: 0.004 }, { day: "2026-11-28", runs: 3, cost_usd: 0.016 }],
  generated_at: "2026-11-28T12:00:00+00:00",
};

function wrap(ui: React.ReactNode, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><AuthProvider><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></AuthProvider></QueryClientProvider>);
}

describe("Ops dashboard", () => {
  it("shows cost per verdict, cache rate, fallbacks, approvals and injections", async () => {
    vi.spyOn(api, "ops").mockResolvedValue(ops);
    wrap(<OpsPage />);
    expect(await screen.findByText("cost per verdict")).toBeInTheDocument();
    expect(screen.getByText("$0.0050")).toBeInTheDocument();
    expect(screen.getByText("cache hit rate").closest("li")).toHaveTextContent("25%");
    expect(screen.getByText("2 / 1")).toBeInTheDocument();
    expect(screen.getByLabelText("Scoring backends")).toHaveTextContent("fine-tuned model");
    expect(screen.getByRole("table")).toHaveTextContent("1.2 s");
  });

  it("invites a first run when there is no data", async () => {
    vi.spyOn(api, "ops").mockResolvedValue({ ...ops, runs: { total: 0, by_status: {}, by_kind: {} } });
    wrap(<OpsPage />);
    expect(await screen.findByText("No runs yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Validate an idea" })).toHaveAttribute("href", "/validate");
  });
});

describe("Charts", () => {
  it("stack bar has a legend with values and shares, never colour alone", () => {
    render(<StackBar title="t" parts={[{ key: "a", label: "alpha", value: 3, color: "bg-s1" }, { key: "b", label: "beta", value: 1, color: "bg-s2" }]} />);
    const legend = screen.getByText("alpha").closest("figcaption")!;
    expect(within(legend).getByText("75%")).toBeInTheDocument();
    expect(within(legend).getByText("25%")).toBeInTheDocument();
  });
});

describe("Command palette", () => {
  it("filters commands and navigates with Enter", async () => {
    const close = vi.fn();
    wrap(<Routes><Route path="/" element={<CommandPalette isOpen open={() => {}} close={close} />} /><Route path="/ops" element={<p>ops page</p>} /></Routes>);
    await userEvent.type(screen.getByLabelText("Search commands"), "ops");
    expect(screen.getAllByRole("option")).toHaveLength(1);
    await userEvent.keyboard("{Enter}");
    expect(close).toHaveBeenCalled();
    expect(await screen.findByText("ops page")).toBeInTheDocument();
  });
});
