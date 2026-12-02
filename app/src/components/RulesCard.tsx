import { useEffect, useState } from "react";
import { Button, Card } from "./ui";
import {
  createMerchantRule,
  deleteMerchantRule,
  updateMerchantRule,
} from "../services/api/banking.api";
import { getExpenseCategories } from "../services/api/expense.api";
import { getIncomeCategories } from "../services/api/income.api";
import { describeError } from "../services/api/errors";
import type { ExpenseCategory, IncomeCategory, MerchantRule } from "../types";

type Direction = "out" | "in";
type Option = { id: string; name: string };

const fieldClass =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400";

// One form for both jobs. Adding lets you pick the direction; editing does not,
// because the category list (and the database) depends on it.
function RuleForm({
  initial,
  lockDirection,
  expense,
  income,
  onSave,
  onCancel,
}: {
  initial: { direction: Direction; pattern: string; category: string };
  lockDirection: boolean;
  expense: Option[];
  income: Option[];
  onSave: (v: { direction: Direction; pattern: string; category: string }) => Promise<void>;
  onCancel: () => void;
}) {
  const [direction, setDirection] = useState<Direction>(initial.direction);
  const [pattern, setPattern] = useState(initial.pattern);
  const [category, setCategory] = useState(initial.category);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const options = direction === "out" ? expense : income;
  // A category from the other direction's list must not survive a switch.
  const valid = options.some((o) => o.id === category);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      await onSave({ direction, pattern, category });
    } catch (err) {
      setError(describeError(err, "Could not save the rule."));
      setBusy(false);
    }
  }

  return (
    <div className="px-5 py-4 space-y-3 bg-stone-50/60">
      <div className="flex flex-wrap gap-2">
        {!lockDirection && (
          <select
            aria-label="Direction"
            className={fieldClass}
            value={direction}
            onChange={(e) => {
              setDirection(e.target.value as Direction);
              setCategory("");
            }}
          >
            <option value="out">Money out</option>
            <option value="in">Money in</option>
          </select>
        )}
        <input
          aria-label="Name starts with"
          className={`${fieldClass} flex-1 min-w-40`}
          placeholder="Name starts with, e.g. rimi"
          value={pattern}
          onChange={(e) => setPattern(e.target.value)}
        />
        <select
          aria-label="Category"
          className={fieldClass}
          value={valid ? category : ""}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">Choose category</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
      </div>
      <p className="text-xs text-stone-400">
        Matches every name that starts with this, ignoring capitals, digits and
        punctuation: “rimi” also catches “RIMI Hyper 12”.
      </p>
      {error && <p className="text-xs text-rose-500 whitespace-pre-line">{error}</p>}
      <div className="flex gap-2">
        <Button disabled={busy || !valid || pattern.trim().length < 3} onClick={submit}>
          {busy ? "Saving…" : "Save"}
        </Button>
        <Button variant="secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

export default function RulesCard({
  rules,
  onChanged,
}: {
  rules: MerchantRule[];
  onChanged: () => Promise<void>;
}) {
  const [expense, setExpense] = useState<ExpenseCategory[]>([]);
  const [income, setIncome] = useState<IncomeCategory[]>([]);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([getExpenseCategories(), getIncomeCategories()])
      .then(([e, i]) => {
        setExpense(e);
        setIncome(i);
      })
      .catch((err) => setError(describeError(err, "Could not load categories.")));
  }, []);

  async function remove(id: string) {
    setError("");
    try {
      await deleteMerchantRule(id);
      await onChanged();
    } catch (err) {
      setError(describeError(err, "Could not remove the rule."));
    }
  }

  return (
    <Card>
      <div className="px-5 py-4 border-b border-stone-50 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-stone-900">
            Remembered shops and sources
          </h2>
          <p className="text-xs text-stone-400 mt-0.5">
            Transactions from these are booked into the category you chose, and
            shown in the Inbox to check. Add the ones you know, or fix a wrong one.
          </p>
        </div>
        {!adding && (
          <Button
            variant="secondary"
            className="shrink-0"
            onClick={() => {
              setAdding(true);
              setEditing(null);
            }}
          >
            Add
          </Button>
        )}
      </div>

      {adding && (
        <RuleForm
          initial={{ direction: "out", pattern: "", category: "" }}
          lockDirection={false}
          expense={expense}
          income={income}
          onCancel={() => setAdding(false)}
          onSave={async (v) => {
            await createMerchantRule(v);
            await onChanged();
            setAdding(false);
          }}
        />
      )}

      {rules.length === 0 && !adding ? (
        <p className="px-5 py-6 text-sm text-stone-400 text-center">
          Nothing remembered yet. Accepting a transaction in the Inbox can remember
          its name, or press Add.
        </p>
      ) : (
        <div className="divide-y divide-stone-50">
          {rules.map((r) =>
            editing === r.id ? (
              <RuleForm
                key={r.id}
                initial={{ direction: r.direction, pattern: r.pattern, category: r.category }}
                lockDirection
                expense={expense}
                income={income}
                onCancel={() => setEditing(null)}
                onSave={async (v) => {
                  await updateMerchantRule(r.id, { pattern: v.pattern, category: v.category });
                  await onChanged();
                  setEditing(null);
                }}
              />
            ) : (
              <div key={r.id} className="px-5 py-3 flex items-center justify-between gap-3">
                <p className="text-sm text-stone-700 min-w-0 truncate">
                  <span className="font-medium">{r.pattern}…</span>
                  <span className="text-stone-400">
                    {" "}
                    → {r.category_name}
                    {r.direction === "in" ? " (income)" : ""}
                  </span>
                </p>
                <div className="flex gap-2 shrink-0">
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setEditing(r.id);
                      setAdding(false);
                    }}
                  >
                    Edit
                  </Button>
                  <Button variant="secondary" onClick={() => remove(r.id)}>
                    Remove
                  </Button>
                </div>
              </div>
            ),
          )}
        </div>
      )}
      {error && <p className="px-5 pb-4 text-xs text-rose-500">{error}</p>}
    </Card>
  );
}
