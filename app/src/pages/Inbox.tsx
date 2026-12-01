import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button, Card } from "../components/ui";
import Navbar from "../components/Navbar";
import {
  EmptyState,
  ErrorState,
  SettingsSkeleton,
} from "../components/StateViews";
import {
  acceptBankTransaction,
  getInbox,
  ignoreBankTransaction,
} from "../services/api/banking.api";
import { getExpenseCategories } from "../services/api/expense.api";
import { getIncomeCategories } from "../services/api/income.api";
import { describeError } from "../services/api/errors";
import { formatMoney } from "../utils/currency";
import type { BankTransaction, ExpenseCategory, IncomeCategory } from "../types";

const selectClass =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400 min-w-0";

export default function Inbox() {
  const navigate = useNavigate();
  const [rows, setRows] = useState<BankTransaction[]>([]);
  const [expenseCategories, setExpenseCategories] = useState<ExpenseCategory[]>([]);
  const [incomeCategories, setIncomeCategories] = useState<IncomeCategory[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const [inbox, expense, income] = await Promise.all([
        getInbox(),
        getExpenseCategories(),
        getIncomeCategories(),
      ]);
      setRows(inbox);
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

  async function resolve(row: BankTransaction, action: "accept" | "ignore") {
    setBusy(row.id);
    setRowErrors((e) => ({ ...e, [row.id]: "" }));
    try {
      if (action === "accept") {
        await acceptBankTransaction(row.id, chosen[row.id]);
      } else {
        await ignoreBankTransaction(row.id);
      }
      setRows((current) => current.filter((r) => r.id !== row.id));
    } catch (err) {
      setRowErrors((e) => ({
        ...e,
        [row.id]: describeError(err, "Could not save this one. Try again."),
      }));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="min-h-screen bg-stone-50">
      <Navbar />
      <div className="max-w-2xl mx-auto px-4 sm:px-6 py-6 sm:py-8 pb-28 md:pb-8 space-y-4">
        {loading ? (
          <SettingsSkeleton />
        ) : loadError ? (
          <ErrorState message={loadError} onRetry={load} />
        ) : rows.length === 0 ? (
          <Card>
            <EmptyState
              title="Nothing to review"
              hint="Sync a bank account and its new transactions will show up here, ready to be sorted into categories."
              actionLabel="Bank connection"
              onAction={() => navigate("/bank")}
            />
          </Card>
        ) : (
          <>
            <div className="flex items-center justify-between px-1">
              <h1 className="text-xs font-medium text-stone-400 uppercase tracking-widest">
                {rows.length} to review
              </h1>
              <Link to="/bank" className="text-sm font-medium text-amber-700">
                Bank connection
              </Link>
            </div>
            {rows.map((row) => {
              const incoming = row.direction === "in";
              const options = incoming ? incomeCategories : expenseCategories;
              const amount = formatMoney(
                (incoming ? 1 : -1) * Number(row.amount),
                row.currency,
              );
              return (
                <Card key={row.id}>
                  <div className="px-5 py-4 space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-stone-800 truncate">
                          {row.counterparty || row.description || "Unknown"}
                        </p>
                        <p className="text-xs text-stone-400 mt-0.5">
                          {row.booked_on}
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
                        value={chosen[row.id] ?? ""}
                        onChange={(e) =>
                          setChosen((c) => ({ ...c, [row.id]: e.target.value }))
                        }
                      >
                        <option value="">Choose a category</option>
                        {options.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </select>
                      <Button
                        disabled={!chosen[row.id] || busy === row.id}
                        onClick={() => resolve(row, "accept")}
                      >
                        Add
                      </Button>
                      <Button
                        variant="secondary"
                        disabled={busy === row.id}
                        onClick={() => resolve(row, "ignore")}
                      >
                        Skip
                      </Button>
                    </div>
                    {rowErrors[row.id] && (
                      <p className="text-xs text-rose-500">{rowErrors[row.id]}</p>
                    )}
                  </div>
                </Card>
              );
            })}
          </>
        )}
      </div>
    </div>
  );
}
