import { useState } from "react";
import { setMonthPlan } from "../services/api/stats.api";
import { updateExpenseCategoryRemainder } from "../services/api/expense.api";
import { describeError } from "../services/api/errors";
import MoneyEditor from "./MoneyEditor";
import type { PlanSummary, Stats } from "../types";

// Where the unexpected limit comes from, line by line, so a number that went
// down always says why.
export default function BudgetCard({
  summary,
  categories,
  wallet,
  month,
  year,
  money,
  onChanged,
}: {
  summary: PlanSummary;
  categories: Stats[];
  wallet: string;
  month: number;
  year: number;
  money: (value: number) => string;
  onChanged: () => Promise<void>;
}) {
  const [editing, setEditing] = useState<"savings" | "unexpected" | null>(null);
  const [error, setError] = useState("");

  const remainder = categories.find((c) => c.is_remainder);
  const manual = summary.manual_unexpected;
  const limit = manual ?? summary.auto_unexpected;
  const fromSavings = summary.savings - summary.saved;

  async function save(data: { savings?: number | null; unexpected?: number | null }) {
    await setMonthPlan({ wallet, month, year, ...data });
    await onChanged();
    setEditing(null);
  }

  async function choose(id: string) {
    setError("");
    try {
      await updateExpenseCategoryRemainder(id);
      await onChanged();
    } catch (err) {
      setError(describeError(err, "Could not save the category."));
    }
  }

  const line = "flex items-baseline justify-between gap-3 text-sm";
  const amount = "tabular-nums text-stone-900";
  const link = "text-xs font-medium text-amber-700 ml-2";

  return (
    <div className="bg-white rounded-2xl shadow-sm p-5 space-y-2">
      <div className={line}>
        <span className="text-stone-500">Income this month</span>
        <span className={amount}>{money(summary.income)}</span>
      </div>

      {editing === "savings" ? (
        <MoneyEditor
          label="Put aside this month"
          initial={summary.savings}
          onSave={(value) => save({ savings: value })}
          onCancel={() => setEditing(null)}
        />
      ) : (
        <div className={line}>
          <span className="text-stone-500">
            Put aside
            <button className={link} onClick={() => setEditing("savings")}>
              change
            </button>
          </span>
          <span className={amount}>−{money(summary.savings)}</span>
        </div>
      )}

      <div className={line}>
        <span className="text-stone-500">Fixed</span>
        <span className={amount}>−{money(summary.fixed)}</span>
      </div>
      <div className={line}>
        <span className="text-stone-500">Other varying limits</span>
        <span className={amount}>−{money(summary.varying)}</span>
      </div>
      {summary.overspent.map((o) => (
        <div key={o.name} className={`${line} text-rose-500`}>
          <span>{o.name}: over its limit</span>
          <span className="tabular-nums">−{money(o.over)}</span>
        </div>
      ))}

      <div className="border-t border-stone-100 pt-3 mt-3">
        {!remainder ? (
          <label className="block text-sm text-stone-500 space-y-2">
            <span>Which category gets what is left?</span>
            <select
              className="block w-full border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white"
              value=""
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">Choose category</option>
              {categories
                .filter((c) => c.category_type === "floating")
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.category_name}
                  </option>
                ))}
            </select>
          </label>
        ) : editing === "unexpected" ? (
          <MoneyEditor
            label={`${remainder.category_name} limit, set by hand`}
            initial={Math.max(limit, 0)}
            onSave={(value) => save({ unexpected: value })}
            onCancel={() => setEditing(null)}
          />
        ) : (
          <>
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-sm font-medium text-stone-800">
                {remainder.category_name} limit
                <button className={link} onClick={() => setEditing("unexpected")}>
                  change
                </button>
              </span>
              <span
                className={`text-xl font-semibold tabular-nums ${
                  limit < 0 ? "text-rose-600" : "text-stone-900"
                }`}
              >
                {money(limit)}
              </span>
            </div>
            {manual !== null && (
              <p className="text-xs text-stone-400 mt-1">
                Set by hand. Calculated: {money(summary.auto_unexpected)}.
                <button className={link} onClick={() => save({ unexpected: null })}>
                  use calculated
                </button>
              </p>
            )}
            {limit < 0 && (
              <p className="text-xs text-rose-500 mt-1">
                Short by {money(-limit)}: income does not cover the plan and the
                savings goal.
              </p>
            )}
          </>
        )}
      </div>

      <div className={`${line} pt-1`}>
        <span className="text-stone-500">
          {summary.saved >= 0 ? "Not spent so far" : "Spent beyond income"}
        </span>
        <span
          className={`tabular-nums ${summary.saved < 0 ? "text-rose-600" : "text-stone-900"}`}
        >
          {money(Math.abs(summary.saved))}
        </span>
      </div>
      {summary.savings > 0 && fromSavings > 0 && (
        <p className="text-xs text-rose-500">
          {money(fromSavings)} of the {money(summary.savings)} you meant to put
          aside is already used.
        </p>
      )}
      {error && <p className="text-xs text-rose-500">{error}</p>}
    </div>
  );
}
