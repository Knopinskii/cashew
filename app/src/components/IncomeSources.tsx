import { useState } from "react";
import { Link } from "react-router-dom";
import MoneyEditor from "./MoneyEditor";
import AddPlannedIncome from "./AddPlannedIncome";
import { setMonthIncome } from "../services/api/stats.api";
import { describeError } from "../services/api/errors";
import type { IncomeSource } from "../types";

const iconButton =
  "shrink-0 w-7 h-7 flex items-center justify-center rounded-full text-stone-400 transition-colors";

function Icon({ d }: { d: string }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className="w-3.5 h-3.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={d} />
    </svg>
  );
}

// Each source with what is expected and what has arrived.
export default function IncomeSources({
  sources,
  monthOver,
  wallet,
  month,
  year,
  money,
  onChanged,
}: {
  sources: IncomeSource[];
  monthOver: boolean;
  wallet: string;
  month: number;
  year: number;
  money: (value: number) => string;
  onChanged: () => Promise<void>;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const [everyMonth, setEveryMonth] = useState(true);
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState<string | null>(null);

  // A planned 0 is how "not this month" is stored, so there is nothing to show.
  const shown = sources.filter((s) => (s.planned ?? 0) > 0 || s.actual > 0);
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

  // Removes the expectation only; money that arrived stays recorded.
  async function remove(id: string, amount: number | null, every: boolean) {
    setError("");
    try {
      await save(id, amount, every);
      setRemoving(null);
    } catch (err) {
      setError(describeError(err, "Could not remove it."));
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
                <div className="flex flex-wrap items-center gap-x-2">
                  <p className="text-xs text-stone-400">
                    {done
                      ? "arrived"
                      : monthOver
                        ? "month is over"
                        : partial
                          ? "partly arrived"
                          : "waiting"}
                    {s.overridden && " · changed for this month"}
                    {partial && !monthOver && (
                      <button className={`${link} ml-2`} onClick={() => close(s)}>
                        that's all
                      </button>
                    )}
                  </p>
                  <div className="flex -ml-1.5">
                    <button
                      type="button"
                      aria-label={`Change ${s.name}`}
                      title="Change"
                      className={`${iconButton} hover:text-amber-700 hover:bg-amber-50`}
                      onClick={() => open(s)}
                    >
                      <Icon d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z" />
                    </button>
                    {(planned ?? 0) > 0 && (
                      <button
                        type="button"
                        aria-label={`Remove ${s.name}`}
                        title="Remove"
                        className={`${iconButton} hover:text-rose-500 hover:bg-rose-50`}
                        onClick={() => setRemoving(removing === s.id ? null : s.id)}
                      >
                        <Icon d="M4 7h16M10 11v6M14 11v6M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
              <span className="w-24 text-right tabular-nums text-stone-400">
                {planned === null ? "—" : money(planned)}
              </span>
              <span className="w-24 text-right tabular-nums text-stone-900">
                {s.actual > 0 ? money(s.actual) : "—"}
              </span>
            </div>
            {removing === s.id && (
              <div className="pl-6 space-y-1 text-xs text-stone-500">
                <p className="flex flex-wrap gap-x-3">
                  <span>Stop expecting it:</span>
                  {s.usual === null ? (
                    <button className="font-medium text-rose-500" onClick={() => remove(s.id, null, false)}>
                      yes, remove
                    </button>
                  ) : (
                    <>
                      <button className="font-medium text-rose-500" onClick={() => remove(s.id, 0, false)}>
                        this month
                      </button>
                      <button className="font-medium text-rose-500" onClick={() => remove(s.id, null, true)}>
                        every month
                      </button>
                    </>
                  )}
                  <button className="font-medium text-stone-400" onClick={() => setRemoving(null)}>
                    cancel
                  </button>
                </p>
                {s.actual > 0 && (
                  <p>
                    Money already received stays. Delete it in{" "}
                    <Link to="/dashboard" className={link}>
                      Transactions
                    </Link>
                    .
                  </p>
                )}
              </div>
            )}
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

      <AddPlannedIncome
        key={`${year}-${month}`}
        sources={sources}
        wallet={wallet}
        month={month}
        year={year}
        money={money}
        onChanged={onChanged}
      />
      {error && <p className="text-xs text-rose-500">{error}</p>}
    </div>
  );
}
