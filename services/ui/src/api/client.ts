// Typed API client. The API address comes from window.__ENV__ at runtime (never baked into the build).
import { fetchEventSource } from "@microsoft/fetch-event-source";
import type { IdeaSummary, IdeaVersion, Niche, NicheDetail, OpsSummary, Profile, Run, RunEvent, User } from "./types";
import { Verdict } from "./types";

declare global {
  interface Window { __ENV__?: { API_URL?: string } }
}

export const apiBase = () => (window.__ENV__?.API_URL ?? "/api").replace(/\/$/, "");

let accessToken: string | null = null;
export const setToken = (t: string | null) => { accessToken = t; };
export const hasToken = () => accessToken !== null;

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) {
    super(message);
  }
}

async function raw(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const res = await fetch(`${apiBase()}${path}`, { ...init, headers, credentials: "include" });
  if (res.status === 401 && retry && !path.startsWith("/auth/")) {
    if (await refresh()) return raw(path, init, false);
  }
  return res;
}

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await raw(path, init);
  } catch {
    throw new ApiError(0, "network", "Can't reach the server. Check your connection and try again.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = body?.error ?? {};
    throw new ApiError(res.status, e.code ?? "error", e.message ?? `Request failed (${res.status})`, e.details);
  }
  return body as T;
}

export async function refresh(): Promise<boolean> {
  try {
    const res = await fetch(`${apiBase()}/auth/refresh`, { method: "POST", credentials: "include" });
    if (!res.ok) return false;
    const body = await res.json();
    setToken(body.access_token);
    return true;
  } catch {
    return false;
  }
}

type TokenOut = { access_token: string; user: User };
const post = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  register: async (email: string, password: string, name: string) => {
    const r = await json<TokenOut>("/auth/register", post({ email, password, name }));
    setToken(r.access_token);
    return r.user;
  },
  login: async (email: string, password: string) => {
    const r = await json<TokenOut>("/auth/login", post({ email, password }));
    setToken(r.access_token);
    return r.user;
  },
  logout: async () => { await json<void>("/auth/logout", { method: "POST" }).catch(() => undefined); setToken(null); },
  me: () => json<User>("/auth/me"),
  getProfile: () => json<Profile | null>("/profile"),
  saveProfile: (p: Profile) => json<Profile>("/profile", { method: "PUT", body: JSON.stringify(p) }),
  validate: (idea: string, opts: { title?: string; idea_id?: string; budget_usd?: number } = {}) =>
    json<Run>("/validate", post({ idea, ...opts })),
  discover: (niche: string | null, count = 5, budget_usd?: number) =>
    json<Run>("/discover", post({ niche: niche || null, count, budget_usd })),
  run: (id: string) => json<Run>(`/runs/${id}`),
  answer: (id: string, question_id: string, answer: string) =>
    json<Run>(`/runs/${id}/answer`, post({ question_id, answer })),
  approve: (id: string, approve: boolean) => json<Run>(`/runs/${id}/approve`, post({ approve })),
  ideas: () => json<IdeaSummary[]>("/ideas"),
  versions: async (ideaId: string) => {
    const vs = await json<IdeaVersion[]>(`/ideas/${ideaId}/versions`);
    return vs.map((v) => ({ ...v, verdict: v.verdict ? Verdict.parse(v.verdict) : null }));
  },
  whatif: (ideaId: string, change_index: number, version?: number) =>
    json<Run>(`/ideas/${ideaId}/whatif`, post({ change_index, version })),
  challenge: (ideaId: string, dimension: string, claim: string, version?: number) =>
    json<Run>(`/ideas/${ideaId}/challenge`, post({ dimension, claim, version })),
  compare: (a: string, b: string) => json<CompareOut>(`/compare?a=${a}&b=${b}`),
  ops: () => json<OpsSummary>("/ops/summary"),
  niches: (status?: string) => json<{ available: boolean; niches: Niche[] }>(`/niches${status ? `?status=${status}` : ""}`),
  niche: (id: string) => json<NicheDetail>(`/niches/${encodeURIComponent(id)}`),
};

export type CompareSide = {
  idea_id: string; title: string; version: number; verdict: string; stability?: string; score?: number | null;
  confidence?: number; scores: Record<string, number>;
};
export type CompareOut = { a: CompareSide; b: CompareSide; dimensions: string[]; better: Record<string, "a" | "b" | "tie"> };

/** Live progress (U3): SSE with the auth header, reconnects automatically with Last-Event-ID. */
export function streamRun(runId: string, onEvent: (e: RunEvent) => void, signal: AbortSignal): Promise<void> {
  return fetchEventSource(`${apiBase()}/runs/${runId}/events`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    credentials: "include",
    signal,
    openWhenHidden: true,
    onmessage(msg) {
      if (!msg.data || msg.event === "ping") return;
      try {
        const e = JSON.parse(msg.data) as RunEvent;
        onEvent({ ...e, id: msg.id });
      } catch { /* ignore malformed frames */ }
    },
    onerror(err) {
      if (signal.aborted) throw err;
      return 1500; // retry after 1.5 s
    },
  });
}
