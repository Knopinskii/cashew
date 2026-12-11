import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Navbar from "../components/Navbar";
import { getStats, setMonthLimit } from "../services/api/stats.api";
import BudgetCard from "../components/BudgetCard";
import AddPlannedExpense from "../components/AddPlannedExpense";
import MoneyEditor from "../components/MoneyEditor";
import { formatMoney } from "../utils/currency";
import { useWalletStore } from "../store/useWalletStore";
import PeriodSwitcher from "../components/PeriodSwitcher";
import { ErrorState, EmptyState, PlanSkeleton } from "../components/StateViews";
import type { PlanSummary, Stats } from "../types";

// The chart library is only downloaded when this tab is opened, so the rest
// of the app does not carry it.
const SpendingChart = lazy(() => import("../components/SpendingChart"));

const tabs = [
  { label: "Plan", to: "/plan", view: "plan" },
  { label: "Categories", to: "/plan?tab=categories", view: "categories" },
  { label: "Charts", to: "/plan?tab=charts", view: "charts" },
];

export default function StatsPage() {
  const navigate = useNavigate();
  // The tab lives in the address, so a reload stays where you were and the
  // menu link always opens the plan itself.
  const [params] = useSearchParams();
  const tab = params.get("tab");
  const view = tab === "categories" || tab === "charts" ? tab : "plan";
  const showCategories = view === "categories";
  const [stats, setStats] = useState<Stats[]>([]);
  const [summary, setSummary] = useState<PlanSummary | null>(null);
  // Which category's limit for this month is being edited.
  const [editing, setEditing] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [error, setError] = useState<string | null>(null);

  const wallets = useWalletStore((s) => s.wallets);
  const activeWallet = useWalletStore((s) => s.activeWallet);
  const month = useWalletStore((s) => s.month);
  const year = useWalletStore((s) => s.year);
  const activeWalletObj = wallets.find((w) => w.id === activeWallet);

  // Only the answer to the latest request counts. Switching month or wallet
  // starts a new one, and a late reply to the old one (a 404 for a wallet that
  // no longer exists, say) must not overwrite it.
  const latest = useRef(0);

  const fetchPlan = useCallback(async () => {
    if (!activeWallet) return;
    const request = ++latest.current;
    try {
      const data = await getStats(activeWallet, month, year);
      if (request !== latest.current) return;
      setStats(data.categories);
      setSummary(data.summary);
      setError(null);
    } catch {
      if (request === latest.current) setError("Failed to load plan");
    } finally {
      if (request === latest.current) setLoading(false);
    }
  }, [activeWallet, month, year]);

  // The retry button and the effect show the skeleton; edits refresh in place.
  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    await fetchPlan();
  }, [fetchPlan]);

  useEffect(() => {
    setEditing(null);
    void load();
  }, [load]);

  function limitEditor(item: Stats) {
    const save = async (amount: number | null, note = "") => {
      await setMonthLimit({ category: item.id, month, year, amount, note });
      await fetchPlan();
      setEditing(null);
    };
    return (
      <MoneyEditor
        label={`${item.category_name}: limit for this month only`}
        initial={item.monthly_limit}
        initialNote={item.note}
        onSave={save}
        onCancel={() => setEditing(null)}
        onReset={item.overridden ? () => save(null) : undefined}
      />
    );
  }

  // A fixed cost has no meaningful progress bar: it is either paid or it is
  // not, and a bar that jumps from empty to full teaches nothing.
  // Categories with an explicit position lead, in that order. The rest follow
  // biggest limit first, so what matters most for the month comes early
  // instead of following alphabetical luck.
  const byLimit = (a: Stats, b: Stats) =>
    (a.position || Infinity) - (b.position || Infinity) ||
    (b.monthly_limit ?? 0) - (a.monthly_limit ?? 0) ||
    a.category_name.localeCompare(b.category_name);
  const fixed = stats.filter((s) => s.category_type === "stable").sort(byLimit);
  const varying = stats.filter((s) => s.category_type !== "stable").sort(byLimit);

  // A fixed cost with no limit set still counts as covered once it is paid,
  // so it does not drag the expected total down to nothing.
  const expectedOf = (item: Stats) =>
    (item.monthly_limit ?? 0) > 0 ? (item.monthly_limit ?? 0) : (item.spent ?? 0);

  const money = (value: number) =>
    formatMoney(value, activeWalletObj?.currency ?? "");

  // Where a category's overspending went, and what it is called there.
  const remainderName =
    stats.find((s) => s.is_remainder)?.category_name ?? "the remainder";
  const movedIn = stats
    .filter((s) => s.moved_out > 0)
    .map((s) => `${money(s.moved_out)} ${s.category_name}`)
    .join(", ");

  return (
    <div className="min-h-screen bg-stone-50">
      <Navbar />

      <div className="max-w-2xl mx-auto px-4 sm:px-6 py-6 sm:py-8 pb-28 md:pb-8 space-y-6">
        <h1 className="text-xl font-semibold text-stone-800">Plan</h1>

        <PeriodSwitcher />

        <div className="flex gap-1 p-1 bg-stone-100 rounded-2xl w-fit">
          {tabs.map((tab) => {
            const active = tab.view === view;
            return (
              <Link
                key={tab.to}
                to={tab.to}
                replace
                aria-current={active ? "page" : undefined}
                className={`px-4 py-1.5 text-sm font-medium rounded-xl transition-colors ${
                  active
                    ? "bg-white text-amber-700 shadow-sm"
                    : "text-stone-500 hover:text-stone-700"
                }`}
              >
                {tab.label}
              </Link>
            );
          })}
        </div>

        {loading ? (
          <PlanSkeleton />
        ) : error ? (
          <ErrorState message={error} onRetry={load} />
        ) : stats.length === 0 ? (
          <EmptyState
            title="No expense categories yet"
            hint="Categories with a monthly limit show up here as progress bars."
            actionLabel="Create one in Settings"
            onAction={() => navigate("/settings")}
          />
        ) : (
          <>
            {view === "plan" && summary && activeWallet && (
              <BudgetCard
                key={`${activeWallet}-${year}-${month}`}
                summary={summary}
                categories={stats}
                wallet={activeWallet}
                month={month}
                year={year}
                money={money}
                onChanged={fetchPlan}
              />
            )}

            {showCategories && varying.length > 0 && (
              <div>
                <p className="text-xs font-medium text-stone-400 uppercase tracking-widest mb-2 px-1">
                  Varies
                </p>
                <div className="space-y-3">
                  {varying.map((item) => {
                    const spent = item.spent ?? 0;
                    const limit = item.monthly_limit ?? 0;
                    // At the limit is not "within" it: the budget is gone.
                    const isOver = item.is_remainder
                      ? spent > limit && spent > 0
                      : limit > 0 && spent >= limit;
                    const percent =
                      limit > 0 ? Math.min((spent / limit) * 100, 100) : 0;
                    const left = limit - spent;

                    return (
                      <div
                        key={item.id}
                        className={`rounded-2xl p-4 shadow-sm ${
                          isOver ? "bg-rose-50" : "bg-white"
                        }`}
                      >
                        <div className="flex justify-between items-baseline gap-3 mb-2.5">
                          <span
                            className={`text-sm font-medium truncate ${
                              isOver ? "text-rose-900" : "text-stone-800"
                            }`}
                          >
                            {item.category_name}
                          </span>
                          <span
                            className={`text-sm font-semibold shrink-0 tabular-nums ${
                              isOver ? "text-rose-600" : "text-stone-900"
                            }`}
                          >
                            {money(spent)}
                            <span
                              className={`font-normal ${
                                isOver ? "text-rose-300" : "text-stone-400"
                              }`}
                            >
                              {limit > 0 ? ` / ${money(limit)}` : ""}
                            </span>
                          </span>
                        </div>

                        <div
                          className={`w-full rounded-full h-2 overflow-hidden ${
                            isOver ? "bg-rose-100" : "bg-stone-100"
                          }`}
                        >
                          <div
                            className={`h-2 rounded-full transition-all ${
                              isOver ? "bg-rose-500" : "bg-amber-500"
                            }`}
                            style={{ width: `${percent}%` }}
                          />
                        </div>

                        {/* "600 of 600" makes you do the subtraction; the number
                            you actually want is what is left. */}
                        <p
                          className={`text-xs mt-2 ${
                            isOver ? "text-rose-500" : "text-stone-400"
                          }`}
                        >
                          {item.is_remainder && limit < 0 && spent === 0
                            ? "Nothing left for it this month"
                            : item.is_remainder
                            ? spent > Math.max(limit, 0)
                              ? `${money(spent - Math.max(limit, 0))} comes out of savings`
                              : `${money(limit - spent)} left · what remains of this month's income`
                            : limit === 0
                            ? "No limit set"
                            : item.moved_out > 0
                              ? // The limit stands and the rest was not lost:
                                // say what it really cost and where it went.
                                `${money(item.actual_spent)} spent · ${money(
                                  item.moved_out,
                                )} over, moved to ${remainderName}`
                              : left > 0
                                ? `${money(left)} left`
                                : left === 0
                                  ? "Limit reached"
                                  : `${money(-left)} over the limit`}
                          {item.is_remainder && movedIn && (
                            <span className="block mt-0.5">
                              Includes {movedIn} over its limit
                            </span>
                          )}
                          {item.note && ` · ${item.note}`}
                          {item.overridden && " · changed for this month"}
                          {!item.is_remainder && editing !== item.id && (
                            <button
                              className="ml-2 font-medium text-amber-700"
                              onClick={() => setEditing(item.id)}
                            >
                              change
                            </button>
                          )}
                        </p>
                        {editing === item.id && (
                          <div className="mt-3">{limitEditor(item)}</div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {showCategories && fixed.length > 0 && (
              <div>
                <p className="text-xs font-medium text-stone-400 uppercase tracking-widest mb-2 px-1">
                  Fixed
                </p>
                <div className="bg-white rounded-2xl shadow-sm overflow-hidden divide-y divide-stone-50">
                  {fixed.map((item) => {
                    const spent = item.spent ?? 0;
                    const expected = expectedOf(item);
                    const settled = spent > 0 && spent >= expected;
                    const partial = spent > 0 && !settled;
                    return (
                      <div
                        key={item.id}
                        className={`px-4 py-3.5 flex flex-wrap items-center gap-3 ${
                          settled ? "bg-emerald-50/60" : ""
                        }`}
                      >
                        <span
                          className={`w-6 h-6 shrink-0 rounded-full flex items-center justify-center text-xs ${
                            settled
                              ? "bg-emerald-500 text-white"
                              : partial
                                ? "border-2 border-amber-400 text-transparent"
                                : "border-2 border-dashed border-stone-200 text-transparent"
                          }`}
                        >
                          ✓
                        </span>
                        <div className="min-w-0 flex-1">
                          <p
                            className={`text-sm font-medium truncate ${
                              settled ? "text-emerald-900" : "text-stone-800"
                            }`}
                          >
                            {item.category_name}
                          </p>
                          <p
                            className={`text-xs ${
                              settled
                                ? "text-emerald-600"
                                : partial
                                  ? "text-amber-600"
                                  : "text-stone-400"
                            }`}
                          >
                            {item.moved_out > 0
                              ? // The bill came in above its usual amount. The
                                // limit stands; the difference is spent from
                                // the remainder, and both figures are shown.
                                `paid ${money(item.actual_spent)} · ${money(
                                  item.moved_out,
                                )} over, moved to ${remainderName}`
                              : settled
                                ? "paid this month"
                                : partial
                                  ? `partly paid · ${item.overridden ? "planned" : "usually"} ${money(expected)}`
                                  : expected > 0
                                    ? `not paid yet · ${item.overridden ? "planned" : "usually"} ${money(expected)}`
                                    : "not paid yet"}
                            {item.note && ` · ${item.note}`}
                            {item.overridden && " · changed for this month"}
                            {editing !== item.id && (
                              <button
                                className="ml-2 font-medium text-amber-700"
                                onClick={() => setEditing(item.id)}
                              >
                                change
                              </button>
                            )}
                          </p>
                        </div>
                        <span
                          className={`text-sm font-semibold shrink-0 tabular-nums ${
                            settled
                              ? "text-emerald-700"
                              : partial
                                ? "text-stone-900"
                                : "text-stone-300"
                          }`}
                        >
                          {spent > 0 ? money(spent) : "—"}
                        </span>
                        {editing === item.id && limitEditor(item)}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {showCategories && activeWallet && (
              <AddPlannedExpense
                key={`${year}-${month}`}
                categories={stats}
                month={month}
                year={year}
                money={money}
                onChanged={fetchPlan}
              />
            )}

            {view === "charts" && (
              <Suspense
                fallback={<div className="h-80 bg-white rounded-2xl border border-stone-200 animate-pulse" />}
              >
                <SpendingChart categories={stats} money={money} />
              </Suspense>
            )}
          </>
        )}
      </div>
    </div>
  );
}
