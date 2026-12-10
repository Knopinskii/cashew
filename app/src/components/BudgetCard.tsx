import { useState } from "react";
import { setMonthPlan } from "../services/api/stats.api";
import { updateExpenseCategoryRemainder } from "../services/api/expense.api";
import { describeError } from "../services/api/errors";
import MoneyEditor from "./MoneyEditor";
import IncomeSources from "./IncomeSources";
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
  const sources = summary.sources;
  const waiting = sources.filter((x) => x.planned !== null && x.actual < x.planned);
  const arrived = sources.filter((x) => x.actual > 0 && x.actual >= (x.planned ?? 0));
  const expectedCount = arrived.length + waiting.length;

  const sum = (list: Stats[], pick: (c: Stats) => number) =>
    list.reduce((total, c) => total + pick(c), 0);
  const others = categories.filter((c) => !c.is_remainder);
  const fixed = others.filter((c) => c.category_type === "stable");
  const varying = others.filter((c) => c.category_type !== "stable");
  const paid = fixed.filter(
    (c) => c.spent > 0 && c.spent >= (c.monthly_limit ?? 0),
  ).length;
  const goalMet = summary.forecast >= summary.savings;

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

  const columns = (planned: string, actual: string) => (
    <>
      <span className="w-24 text-right tabular-nums text-stone-400">{planned}</span>
      <span className="w-24 text-right tabular-nums text-stone-900">{actual}</span>
    </>
  );
  const row = (label: string, planned: number, actual: number, hint?: string) => (
    <div className="flex items-start gap-2 text-sm">
      <div className="flex-1 min-w-0">
        <p className="text-stone-500">{label}</p>
        {hint && <p className="text-xs text-stone-400">{hint}</p>}
      </div>
      {columns(money(planned), money(actual))}
    </div>
  );
  const heading =
    "flex items-baseline gap-2 text-xs font-medium text-stone-400 uppercase tracking-wide";

  return (
    <div className="bg-white rounded-2xl shadow-sm p-5 space-y-2">
      {summary.month_over && (
        <p
          className={`text-sm font-medium rounded-xl px-3 py-2 ${
            summary.saved >= summary.savings
              ? "bg-emerald-50 text-emerald-700"
              : "bg-rose-50 text-rose-600"
          }`}
        >
          Month closed: saved {money(summary.saved)}
          {summary.savings > 0 && ` of ${money(summary.savings)}`}
        </p>
      )}

      <div className={heading}>
        <span className="flex-1">
          Income
          {expectedCount > 0 && ` · ${arrived.length} of ${expectedCount} arrived`}
        </span>
        <span className="w-24 text-right">Plan</span>
        <span className="w-24 text-right">Actual</span>
      </div>
      <IncomeSources
        sources={sources}
        monthOver={summary.month_over}
        wallet={wallet}
        month={month}
        year={year}
        money={money}
        onChanged={onChanged}
      />
      <div className="flex gap-2 text-sm font-medium border-t border-stone-100 pt-2">
        <span className="flex-1 text-stone-700">Total income</span>
        {columns(money(summary.income_planned), money(summary.income_received))}
      </div>

      <div className={`${heading} pt-3`}>Spending</div>
      {row(
        "Fixed",
        summary.fixed,
        sum(fixed, (c) => c.spent),
        fixed.length > 0 ? `${paid} of ${fixed.length} paid` : undefined,
      )}
      {row("Varying", summary.varying, sum(varying, (c) => c.spent))}
      {remainder && row(remainder.category_name, Math.max(limit, 0), remainder.spent)}
      {/* Indented under the remainder, because that is the row these amounts
          are now part of: a category keeps the limit it was given and the
          excess is spent from here instead. */}
      {summary.overspent.map((o) => (
        <div
          key={o.name}
          className="flex items-baseline gap-2 text-xs text-rose-500 pl-3"
        >
          <span className="flex-1">
            {remainder ? "↳ " : ""}
            {o.name} over its limit
            {remainder ? `, moved to ${remainder.category_name}` : ""}
          </span>
          <span className="w-24 text-right tabular-nums">{money(o.over)}</span>
        </div>
      ))}
      <div className="flex gap-2 text-sm font-medium border-t border-stone-100 pt-2">
        <span className="flex-1 text-stone-700">Total spending</span>
        {columns(
          money(summary.fixed + summary.varying + (remainder ? Math.max(limit, 0) : 0)),
          money(summary.spent),
        )}
      </div>

      <div className="border-t border-stone-100 pt-3 mt-3 space-y-2">
        {editing === "savings" ? (
          <MoneyEditor
            label={
              manual === null
                ? "Save this month"
                : "Save this month (the limit set by hand will be recalculated)"
            }
            initial={summary.savings}
            // A new goal means a new limit: a number typed against the old
            // goal would silently stay and the change would look ignored.
            onSave={(value) => save({ savings: value, unexpected: null })}
            onCancel={() => setEditing(null)}
          />
        ) : (
          <div className={line}>
            <span className="text-stone-500">
              Save this month
              <button className={link} onClick={() => setEditing("savings")}>
                change
              </button>
            </span>
            <span className={amount}>{money(summary.savings)}</span>
          </div>
        )}
        {!summary.month_over && (
          <div className={line}>
            <span className="text-stone-500">Forecast left at month end</span>
            <span
              className={`tabular-nums font-medium ${goalMet ? "text-emerald-600" : "text-rose-600"}`}
            >
              {money(summary.forecast)}
              {summary.savings > 0 && (goalMet ? " ✓" : " · below goal")}
            </span>
          </div>
        )}
        {!summary.month_over && waiting.length === 0 && expectedCount > 0 &&
          paid === fixed.length && (
            <p className="text-xs text-emerald-600">
              All income has arrived and all fixed costs are paid.
            </p>
          )}
      </div>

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
            {(() => {
              // A limit below zero allows nothing, so anything spent is over.
              const left = Math.max(limit, 0) - remainder.spent;
              return (
                <div className="mt-2 space-y-1">
                  <div className={line}>
                    <span className="text-stone-500">Spent</span>
                    <span className={amount}>{money(remainder.spent)}</span>
                  </div>
                  {summary.absorbed > 0 && (
                    <p className="text-xs text-stone-400">
                      Includes {money(summary.absorbed)} that went over other
                      categories' limits:{" "}
                      {summary.overspent
                        .map((o) => `${o.name} ${money(o.over)}`)
                        .join(", ")}
                    </p>
                  )}
                  <div className={line}>
                    <span className="text-stone-500">
                      {left < 0 ? "Over the limit by" : "Left to spend"}
                    </span>
                    <span
                      className={`tabular-nums font-medium ${
                        left < 0 ? "text-rose-600" : "text-emerald-600"
                      }`}
                    >
                      {money(Math.abs(left))}
                    </span>
                  </div>
                </div>
              );
            })()}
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
                Short by {money(-limit)}: expected income does not cover the plan and
                the savings goal.
              </p>
            )}
          </>
        )}
      </div>

      {error && <p className="text-xs text-rose-500">{error}</p>}
    </div>
  );
}
