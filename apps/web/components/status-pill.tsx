const TONE: Record<string, string> = {
  draft: "border-slate-700 text-slate-300",
  planning: "border-sky-700 text-sky-300",
  awaiting_approval: "border-amber-700 text-amber-300",
  approved: "border-indigo-700 text-indigo-300",
  building: "border-violet-700 text-violet-300",
  testing: "border-cyan-700 text-cyan-300",
  completed: "border-emerald-700 text-emerald-300",
  failed: "border-rose-700 text-rose-300",
  cancelled: "border-slate-700 text-slate-400",
  archived: "border-slate-800 text-slate-500",
  pending: "border-slate-700 text-slate-300",
  running: "border-violet-700 text-violet-300",
  paused: "border-amber-700 text-amber-300",
  granted: "border-emerald-700 text-emerald-300",
  rejected: "border-rose-700 text-rose-300",
};

export function StatusPill({ value }: { value: string }) {
  const tone = TONE[value] ?? "border-slate-700 text-slate-300";
  return (
    <span
      className={`inline-flex items-center rounded-full border bg-slate-950/60 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${tone}`}
    >
      {value.replaceAll("_", " ")}
    </span>
  );
}
