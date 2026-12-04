import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { DIMENSIONS, DIMENSION_LABEL, type Profile } from "../api/types";
import { ErrorNote, PageTitle, Skeleton } from "../components/Shell";

const GOALS: { id: Profile["goal"]; label: string; text: string; weights: number[] }[] = [
  { id: "course_project", label: "Course project", text: "Finish on time. Feasibility counts most.", weights: [10, 10, 15, 35, 10, 20] },
  { id: "portfolio", label: "Portfolio", text: "Learn and show it off. Balanced, with learning valued.", weights: [15, 15, 15, 25, 10, 20] },
  { id: "startup", label: "Startup", text: "Real demand and room in the market matter most.", weights: [25, 20, 20, 15, 15, 5] },
];

const EMPTY: Profile = { skills: [], hours_per_week: 10, weeks_available: 12, team_size: 1, compute: "laptop", goal: "course_project", interests: [] };

function TagInput({ id, label, hint, value, onChange, suggestions = [] }:
  { id: string; label: string; hint: string; value: string[]; onChange: (v: string[]) => void; suggestions?: string[] }) {
  const [draft, setDraft] = useState("");
  const add = (t: string) => { const v = t.trim().toLowerCase(); if (v && !value.includes(v)) onChange([...value, v]); setDraft(""); };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); }
    if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
  };
  return (
    <div>
      <label className="label" htmlFor={id}>{label}</label>
      <div className="field flex flex-wrap items-center gap-1.5 py-1.5">
        {value.map((t) => (
          <span key={t} className="chip">{t}
            <button type="button" aria-label={`Remove ${t}`} className="ml-0.5 text-muted hover:text-nogo" onClick={() => onChange(value.filter((x) => x !== t))}>×</button>
          </span>
        ))}
        <input id={id} className="min-w-[8rem] flex-1 bg-transparent py-0.5 outline-none" value={draft} onChange={(e) => setDraft(e.target.value)}
               onKeyDown={onKey} onBlur={() => draft && add(draft)} aria-describedby={`${id}-hint`} />
      </div>
      <p id={`${id}-hint`} className="hint mt-1">{hint}</p>
      {suggestions.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {suggestions.filter((s) => !value.includes(s)).map((s) => (
            <button type="button" key={s} className="chip hover:border-ink" onClick={() => add(s)}>+ {s}</button>
          ))}
        </div>
      )}
    </div>
  );
}

export function ProfilePage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const { data, isLoading } = useQuery({ queryKey: ["profile"], queryFn: api.getProfile });
  const [p, setP] = useState<Profile>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (data) setP(data); }, [data]);
  const hours = p.hours_per_week * p.weeks_available * p.team_size;
  const goal = GOALS.find((g) => g.id === p.goal)!;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null); setSaved(null);
    try {
      const out = await api.saveProfile(p);
      qc.setQueryData(["profile"], out);
      setSaved(out.profile_version ?? null);
      if (params.get("welcome")) nav("/validate");
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };

  if (isLoading) return <Skeleton lines={5} />;
  return (
    <>
      <PageTitle command="gonogo profile edit" title={params.get("welcome") ? "Tell us about you" : "Your profile"}
        lead="Verdicts depend on who builds the idea. Changing this re-scores future verdicts; past ones keep the profile they used." />
      {params.get("welcome") && (
        <p role="status" className="mb-6 rounded-tight border border-signal/40 bg-signal/10 px-4 py-3 text-sm">
          Save your profile first — Validate, Discover and History open after that, because every verdict is scored
          against your time, skills and goal.
        </p>
      )}
      <form onSubmit={save} className="grid gap-8 lg:grid-cols-[1fr_21rem]">
        <div className="panel space-y-6 p-6">
          <TagInput id="skills" label="Skills" hint="Press Enter after each one." value={p.skills} onChange={(skills) => setP({ ...p, skills })}
            suggestions={["python", "react", "typescript", "fastapi", "docker", "sql", "machine learning", "flutter"]} />
          <div className="grid gap-4 sm:grid-cols-3">
            <div><label className="label" htmlFor="hpw">Hours per week</label>
              <input id="hpw" type="number" min={1} max={80} className="field num" value={p.hours_per_week}
                     onChange={(e) => setP({ ...p, hours_per_week: Number(e.target.value) })} /></div>
            <div><label className="label" htmlFor="weeks">Weeks available</label>
              <input id="weeks" type="number" min={1} max={104} className="field num" value={p.weeks_available}
                     onChange={(e) => setP({ ...p, weeks_available: Number(e.target.value) })} /></div>
            <div><label className="label" htmlFor="team">Team size</label>
              <input id="team" type="number" min={1} max={20} className="field num" value={p.team_size}
                     onChange={(e) => setP({ ...p, team_size: Number(e.target.value) })} /></div>
          </div>
          <fieldset>
            <legend className="label">Compute you can use</legend>
            <div className="flex flex-wrap gap-2">
              {([["laptop", "Laptop only"], ["free_gpu", "Free GPU (Colab, Kaggle)"], ["paid", "Paid cloud"]] as const).map(([id, l]) => (
                <label key={id} className={`btn-quiet cursor-pointer ${p.compute === id ? "border-signal bg-signal/10 text-signal" : ""}`}>
                  <input type="radio" name="compute" className="sr-only" checked={p.compute === id} onChange={() => setP({ ...p, compute: id })} />{l}
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="label">What is this project for?</legend>
            <div className="grid gap-2 sm:grid-cols-3">
              {GOALS.map((g) => (
                <label key={g.id} className={`cursor-pointer rounded-tight border p-3 transition-[border-color,box-shadow] ${p.goal === g.id ? "border-signal bg-signal/5 ring-4 ring-signal/10" : "border-line bg-surface hover:border-signal/40"}`}>
                  <input type="radio" name="goal" className="sr-only" checked={p.goal === g.id} onChange={() => setP({ ...p, goal: g.id })} />
                  <span className="block font-mono text-sm font-semibold">{g.label}</span>
                  <span className="block text-sm text-muted">{g.text}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <TagInput id="interests" label="Interests" hint="Areas you'd enjoy working on. Discover uses these." value={p.interests}
            onChange={(interests) => setP({ ...p, interests })} suggestions={["edtech", "productivity", "devtools", "careers", "health", "fintech"]} />
          <ErrorNote message={error} />
          <div className="flex items-center gap-3">
            <button className="btn-primary px-5" disabled={busy}>{busy ? "Saving…" : "Save profile"}</button>
            {saved != null && <span role="status" className="text-sm text-go">Profile saved (version {saved}).</span>}
          </div>
        </div>

        <aside className="panel h-fit overflow-hidden lg:sticky lg:top-4" aria-label="How your profile is used">
          <div className="flex items-center justify-between border-b border-line bg-raised/50 px-4 py-2 font-mono text-xs text-muted">
            <span>profile.yaml</span><span>{saved != null ? `saved, v${saved}` : p.profile_version ? `v${p.profile_version}` : "not saved yet"}</span>
          </div>
          <pre className="overflow-x-auto px-4 py-3 font-mono text-[0.78rem] leading-relaxed">
            <span className="tok-com"># the verdict engine reads this</span>{"\n"}
            <span className="tok-key">goal</span>: <span className="tok-str">{p.goal}</span>{"\n"}
            <span className="tok-key">skills</span>: [{p.skills.map((x, i) => <span key={x}><span className="tok-str">{x}</span>{i < p.skills.length - 1 ? ", " : ""}</span>)}]{"\n"}
            <span className="tok-key">compute</span>: <span className="tok-str">{p.compute}</span>{"\n"}
            <span className="tok-key">available_hours</span>: <span className="tok-num">{hours.toLocaleString()}</span>{"  "}
            <span className="tok-com"># {p.hours_per_week} × {p.weeks_available} × {p.team_size}</span>
          </pre>
          <div className="border-t border-line px-4 py-4">
            <p className="font-mono text-xs text-muted">Ideas estimated above {hours.toLocaleString()} h fail the feasibility gate.</p>
            <h2 className="mt-4 text-sm">weights for a {goal.label.toLowerCase()}</h2>
            <ul className="mt-2 space-y-2">
              {DIMENSIONS.map((d, i) => (
                <li key={d} className="grid grid-cols-[1fr_auto] items-center gap-x-2 gap-y-1 text-sm">
                  <span className="font-mono text-xs">{DIMENSION_LABEL[d]}</span><span className="num text-xs font-semibold text-pivot">{goal.weights[i]}</span>
                  <span className="col-span-2 h-1.5 overflow-hidden rounded-[2px] bg-raised">
                    <span className="block h-1.5 rounded-[2px] bg-signal transition-[width] duration-500 ease-out" style={{ width: `${goal.weights[i] / 0.35}%` }} />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </form>
    </>
  );
}
