import { useCallback, useEffect, useState } from "react";
import { Button, Card } from "../components/ui";
import Navbar from "../components/Navbar";
import InboxTabs from "../components/InboxTabs";
import ConfirmButton from "../components/ConfirmButton";
import {
  EmptyState,
  ErrorState,
  SettingsSkeleton,
} from "../components/StateViews";
import {
  acceptBankTransaction,
  acceptSuggested,
  changeReviewCategory,
  confirmAllReview,
  ignoreAllBankTransactions,
  removeAllReview,
  confirmReview,
  getInbox,
  getReview,
  ignoreBankTransaction,
  previewMerchantRule,
  undoReview,
} from "../services/api/banking.api";
import { useInboxStore } from "../store/useInboxStore";
import { getExpenseCategories } from "../services/api/expense.api";
import { getIncomeCategories } from "../services/api/income.api";
import { describeError } from "../services/api/errors";
import { formatMoney } from "../utils/currency";
import type {
  BankTransaction,
  ExpenseCategory,
  IncomeCategory,
  ReviewRow,
} from "../types";

const selectClass =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400 min-w-0";

function InboxRow({
  row,
  options,
  onDone,
}: {
  row: BankTransaction;
  options: { id: string; name: string }[];
  onDone: (id: string) => void;
}) {
  const incoming = row.direction === "in";
  // A remembered shop arrives with its category already chosen.
  const [category, setCategory] = useState(row.suggested_category ?? "");
  const [remember, setRemember] = useState(true);
  const [pattern, setPattern] = useState(row.suggested_pattern ?? "");
  const [others, setOthers] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const canRemember = !row.suggested_category && Boolean(row.suggested_pattern);

  // How many other waiting payments this pattern would also cover, so a pattern
  // that is too broad (every MobilePay payment, say) is visible before saving.
  useEffect(() => {
    if (!canRemember || !remember || pattern.length < 3) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      previewMerchantRule(pattern, row.direction)
        .then(({ matches }) => {
          if (!cancelled) setOthers(matches);
        })
        .catch(() => {
          if (!cancelled) setOthers(null);
        });
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [canRemember, remember, pattern, row.direction]);

  async function accept() {
    setBusy(true);
    setError("");
    try {
      await acceptBankTransaction(
        row.id,
        category,
        canRemember && remember ? pattern : undefined,
      );
      onDone(row.id);
    } catch (err) {
      setError(describeError(err, "Could not save this one. Try again."));
      setBusy(false);
    }
  }

  async function skip() {
    setBusy(true);
    setError("");
    try {
      await ignoreBankTransaction(row.id);
      onDone(row.id);
    } catch (err) {
      setError(describeError(err, "Could not skip this one. Try again."));
      setBusy(false);
    }
  }

  const amount = formatMoney(
    (incoming ? 1 : -1) * Number(row.amount),
    row.currency,
  );

  return (
    <Card>
      <div className="px-5 py-4 space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium text-stone-800 truncate">
              {row.counterparty || row.description || "Unknown"}
            </p>
            <p className="text-xs text-stone-400 mt-0.5">
              {row.bank} · {row.booked_on}
              {row.counterparty && row.description
                ? ` · ${row.description}`
                : ""}
            </p>
          </div>
          <p
            className={`text-sm font-semibold tabular-nums shrink-0 ${
              incoming ? "text-emerald-600" : "text-stone-800"
            }`}
          >
            {amount}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            className={`${selectClass} flex-1`}
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="">Choose a category</option>
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <Button disabled={!category || busy} onClick={accept}>
            Add
          </Button>
          <Button variant="secondary" disabled={busy} onClick={skip}>
            Skip
          </Button>
        </div>

        {row.suggested_category && category === row.suggested_category && (
          <p className="text-xs text-amber-700">Remembered from before</p>
        )}

        {canRemember && category && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-stone-500">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
              />
              Remember names starting with
            </label>
            {remember && (
              <>
                <input
                  className="border border-stone-200 rounded-xl px-2 py-1 text-xs w-36 focus:outline-none focus:ring-2 focus:ring-amber-400"
                  value={pattern}
                  onChange={(e) => setPattern(e.target.value.toLowerCase())}
                />
                {others !== null && (
                  <span className="text-stone-400">
                    {others > 1
                      ? `also covers ${others - 1} more waiting`
                      : "no others waiting"}
                  </span>
                )}
              </>
            )}
          </div>
        )}

        {error && <p className="text-xs text-rose-500">{error}</p>}
      </div>
    </Card>
  );
}

/** A booking a remembered name made by itself. It is already in Transactions;
 *  this is the chance to look at it: confirm, move it to another category, or
 *  take it back (it returns to the inbox and stays there for a hand-picked
 *  category). */
function ReviewCard({
  row,
  options,
  onChanged,
}: {
  row: ReviewRow;
  options: { id: string; name: string }[];
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const incoming = row.direction === "in";
  const amount = formatMoney(
    (incoming ? 1 : -1) * Number(row.amount),
    row.currency,
  );

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      onChanged();
    } catch (err) {
      setError(describeError(err, "That did not work. Try again."));
      setBusy(false);
    }
  }

  return (
    <Card>
      <div className="px-5 py-4 space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-medium text-stone-800 truncate">
              {row.counterparty || row.description || "Unknown"}
            </p>
            <p className="text-xs text-stone-400 mt-0.5">
              {row.bank} · {row.booked_on}
            </p>
          </div>
          <p
            className={`text-sm font-semibold tabular-nums shrink-0 ${
              incoming ? "text-emerald-600" : "text-stone-800"
            }`}
          >
            {amount}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            className={`${selectClass} flex-1`}
            value={row.category ?? ""}
            disabled={busy}
            onChange={(e) =>
              run(() => changeReviewCategory(row.id, e.target.value))
            }
          >
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <Button disabled={busy} onClick={() => run(() => confirmReview(row.id))}>
            OK
          </Button>
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() => run(() => undoReview(row.id))}
          >
            Undo
          </Button>
        </div>
        {error && <p className="text-xs text-rose-500">{error}</p>}
      </div>
    </Card>
  );
}

export default function Inbox() {
  const [rows, setRows] = useState<BankTransaction[]>([]);
  const [review, setReview] = useState<ReviewRow[]>([]);
  const refreshBadge = useInboxStore((s) => s.refresh);
  const [expenseCategories, setExpenseCategories] = useState<ExpenseCategory[]>([]);
  const [incomeCategories, setIncomeCategories] = useState<IncomeCategory[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkNote, setBulkNote] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const [inbox, expense, income, booked] = await Promise.all([
        getInbox(),
        getExpenseCategories(),
        getIncomeCategories(),
        getReview(),
      ]);
      setRows(inbox);
      setReview(booked);
      setExpenseCategories(expense);
      setIncomeCategories(income);
    } catch (err) {
      setLoadError(describeError(err, "Could not load the inbox."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // After a row is handled the others may have new suggestions (a shop was just
  // remembered), so the list is re-read, but quietly: no skeleton, and only rows
  // whose suggestion changed are rebuilt, so what is half typed elsewhere stays.
  const refresh = useCallback(async () => {
    try {
      const [inbox, booked] = await Promise.all([getInbox(), getReview()]);
      setRows(inbox);
      setReview(booked);
    } catch {
      // The row was saved; a stale list is better than an error over it.
    }
    void refreshBadge();
  }, [refreshBadge]);

  const remembered = rows.filter((r) => r.suggested_category).length;

  async function confirmAll() {
    try {
      await confirmAllReview();
    } finally {
      await refresh();
    }
  }

  async function removeAll() {
    try {
      await removeAllReview();
    } finally {
      await refresh();
    }
  }

  async function skipAll() {
    try {
      await ignoreAllBankTransactions();
    } finally {
      await refresh();
    }
  }

  async function acceptAllRemembered() {
    setBulkBusy(true);
    setBulkNote("");
    try {
      const { accepted, skipped } = await acceptSuggested();
      setBulkNote(
        skipped
          ? `Added ${accepted}. ${skipped} could not be added: check the wallet on the bank page.`
          : `Added ${accepted}.`,
      );
      await refresh();
    } catch (err) {
      setBulkNote(describeError(err, "Could not add them. Try again."));
    } finally {
      setBulkBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-stone-50">
      <Navbar />
      <div className="max-w-2xl mx-auto px-4 sm:px-6 py-6 sm:py-8 pb-28 md:pb-8 space-y-4">
        <InboxTabs />
        {loading ? (
          <SettingsSkeleton />
        ) : loadError ? (
          <ErrorState message={loadError} onRetry={load} />
        ) : rows.length === 0 && review.length === 0 ? (
          <Card>
            <EmptyState
              title="Nothing to review"
              hint="Sync a bank account and its new transactions will show up here, ready to be sorted into categories."
            />
            {bulkNote && (
              <p className="text-xs text-stone-500 text-center pb-4">{bulkNote}</p>
            )}
          </Card>
        ) : (
          <>
            {review.length > 0 && (
              <>
                <div className="flex items-center justify-between gap-3 flex-wrap px-1">
                  <div>
                    <h2 className="text-xs font-medium text-amber-700 uppercase tracking-widest">
                      Added automatically · {review.length} to check
                    </h2>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <ConfirmButton
                      label="Remove all"
                      question={`Delete these ${review.length} and skip them?`}
                      onConfirm={removeAll}
                    />
                    <Button variant="secondary" onClick={confirmAll}>
                      OK all
                    </Button>
                  </div>
                </div>
                {review.map((row) => (
                  <ReviewCard
                    key={`${row.id}:${row.category ?? ""}`}
                    row={row}
                    options={row.direction === "in" ? incomeCategories : expenseCategories}
                    onChanged={refresh}
                  />
                ))}
              </>
            )}

            <div className="flex items-center justify-between gap-3 flex-wrap px-1">
              <h1 className="text-xs font-medium text-stone-400 uppercase tracking-widest">
                {rows.length === 0
                  ? "Nothing waiting for a category"
                  : `${rows.length} waiting for a category`}
              </h1>
              {rows.length > 0 && (
                <ConfirmButton
                  label="Skip all"
                  question={`Skip all ${rows.length}?`}
                  onConfirm={skipAll}
                />
              )}
            </div>

            {remembered > 0 && (
              <Card>
                <div className="px-5 py-4 flex items-center justify-between gap-3">
                  <p className="text-sm text-stone-600">
                    {remembered}{" "}
                    {remembered === 1 ? "transaction matches" : "transactions match"}{" "}
                    shops or sources you have sorted before (waiting from earlier).
                  </p>
                  <Button disabled={bulkBusy} onClick={acceptAllRemembered}>
                    {bulkBusy ? "Adding…" : `Add ${remembered}`}
                  </Button>
                </div>
              </Card>
            )}
            {bulkNote && (
              <p className="text-xs text-stone-500 px-1">{bulkNote}</p>
            )}

            {rows.map((row) => (
              <InboxRow
                key={`${row.id}:${row.suggested_category ?? ""}`}
                row={row}
                options={row.direction === "in" ? incomeCategories : expenseCategories}
                onDone={refresh}
              />
            ))}
          </>
        )}
      </div>
    </div>
  );
}
