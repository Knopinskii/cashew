import { useState } from "react";
import MoneyEditor from "./MoneyEditor";
import { setMonthIncome } from "../services/api/stats.api";
import { describeError } from "../services/api/errors";
import type { IncomeSource } from "../types";

// Each source with what is expected and what has arrived.
export default function IncomeSources({
  sources,
  monthOver,
  month,
  year,
  money,
  onChanged,
}: {
  sources: IncomeSource[];
  monthOver: boolean;
  month: number;
  year: number;
  money: (value: number) => string;
  onChanged: () => Promise<void>;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const [everyMonth, setEveryMonth] = useState(true);
  const [error, setError] = useState("");

  const shown = sources.filter((s) => s.planned !== null || s.actual > 0 || s.id === editing);
  const hidden = sources.filter((s) => !shown.includes(s));
  const link = "text-xs font-medium text-amber-700";

  function open(source: IncomeSource) {
    // A source planned for the first time is usually a regular one.
    setEveryMonth(source.usual === null);
    setEditing(source.id);
  }

  async function save(id: string, amount: number | null, every: boolean) {
    await setMonthIncome({ category: id, month, year, amount, every_month: every });
    await onChanged();
    setEditing(null);
  }

  // "That is all that is coming": plan exactly what arrived, this month only.
  async function close(source: IncomeSource) {
    setError("");
    try {
      await save(source.id, source.actual, false);
    } catch (err) {
      setError(describeError(err, "Could not save."));
    }
  }

  return (
    <div className="space-y-2">
      {shown.map((s) => {
        const planned = s.planned;
        const done = s.actual > 0 && (planned === null || s.actual >= planned);
        const partial = s.actual > 0 && !done;
        return (
          <div key={s.id} className="space-y-2">
            <div className="flex items-start gap-2 text-sm">
              <span
                aria-hidden
                className={`w-4 shrink-0 ${done ? "text-emerald-600" : partial ? "text-amber-600" : "text-stone-300"}`}
              >
                {done ? "✓" : partial ? "◐" : "○"}
              </span>
              <div className="flex-1 min-w-0">
                <p className="text-stone-700 truncate">{s.name}</p>
                <p className="text-xs text-stone-400">
                  {done
                    ? "arrived"
                    : monthOver
                      ? "month is over"
                      : partial
                        ? "partly arrived"
                        : "waiting"}
                  {s.overridden && " · changed for this month"}
                  <button className={`${link} ml-2`} onClick={() => open(s)}>
                    change
                  </button>
                  {partial && !monthOver && (
                    <button className={`${link} ml-2`} onClick={() => close(s)}>
                      that's all
                    </button>
                  )}
                </p>
              </div>
              <span className="w-24 text-right tabular-nums text-stone-400">
                {planned === null ? "—" : money(planned)}
              </span>
              <span className="w-24 text-right tabular-nums text-stone-900">
                {s.actual > 0 ? money(s.actual) : "—"}
              </span>
            </div>
            {editing === s.id && (
              <div className="pl-6 space-y-1">
                <MoneyEditor
                  label={`${s.name}: expected amount`}
                  initial={planned ?? (s.actual || null)}
                  onSave={(value) => save(s.id, value, everyMonth)}
                  onCancel={() => setEditing(null)}
                  onReset={s.overridden ? () => save(s.id, null, false) : undefined}
                />
                <label className="flex items-center gap-2 text-xs text-stone-500">
                  <input
                    type="checkbox"
                    checked={everyMonth}
                    onChange={(e) => setEveryMonth(e.target.checked)}
                  />
                  Use for every month
                </label>
              </div>
            )}
          </div>
        );
      })}

      {hidden.length > 0 && (
        <select
          aria-label="Plan another income source"
          className="text-xs text-stone-500 bg-transparent border border-stone-200 rounded-xl px-2 py-1"
          value=""
          onChange={(e) => {
            const source = sources.find((s) => s.id === e.target.value);
            if (source) open(source);
          }}
        >
          <option value="">+ Plan a source</option>
          {hidden.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      )}
      {sources.length === 0 && (
        <p className="text-xs text-stone-400">
          Add income categories in Settings to plan what you expect.
        </p>
      )}
      {error && <p className="text-xs text-rose-500">{error}</p>}
    </div>
  );
}
