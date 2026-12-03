import { useState } from "react";
import { Button } from "./ui";
import { createExpenseCategory } from "../services/api/expense.api";
import { setMonthLimit } from "../services/api/stats.api";
import { describeError } from "../services/api/errors";
import type { Stats } from "../types";

const field =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400";

// Put a fixed cost into this month's plan: a bill that arrived early, say. The
// name picks an existing category or makes a new one, which then shows only in
// the months it is planned or paid.
export default function AddPlannedExpense({
  categories,
  month,
  year,
  money,
  onChanged,
}: {
  categories: Stats[];
  month: number;
  year: number;
  money: (value: number) => string;
  onChanged: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const wanted = name.trim().toLowerCase();
  const existing = categories.find((c) => c.category_name.toLowerCase() === wanted);
  const number = Number(amount.replace(",", "."));
  const valid = wanted !== "" && Number.isFinite(number) && number > 0 && !existing?.is_remainder;

  function close() {
    setOpen(false);
    setName("");
    setAmount("");
    setNote("");
    setError("");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError("");
    try {
      const id =
        existing?.id ?? (await createExpenseCategory(name.trim(), undefined, "stable")).id;
      await setMonthLimit({
        category: id,
        month,
        year,
        amount: Math.round(number * 100) / 100,
        note: note.trim(),
      });
      await onChanged();
      close();
    } catch (err) {
      setError(describeError(err, "Could not add it."));
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>
        + Planned expense
      </Button>
    );
  }

  return (
    <form onSubmit={submit} className="bg-white rounded-2xl shadow-sm p-4 space-y-3">
      <div className="flex flex-wrap gap-2">
        <input
          autoFocus
          aria-label="Name"
          placeholder="Name, e.g. Insurance"
          list="plan-categories"
          maxLength={30}
          className={`${field} flex-1 min-w-40`}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <datalist id="plan-categories">
          {categories
            .filter((c) => !c.is_remainder)
            .map((c) => (
              <option key={c.id} value={c.category_name} />
            ))}
        </datalist>
        <input
          aria-label="Amount"
          placeholder="Amount"
          inputMode="decimal"
          className={`${field} w-28`}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
        />
        <input
          aria-label="Note"
          placeholder="Note (optional)"
          maxLength={60}
          className={`${field} flex-1 min-w-40`}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
      <p className="text-xs text-stone-400">
        {existing?.is_remainder
          ? "That category gets what is left; its limit is changed above."
          : existing?.monthly_limit
            ? `${existing.category_name} already has ${money(existing.monthly_limit)} this month. Saving replaces it.`
            : existing
              ? "Goes into the existing category, for this month only."
              : "A new fixed category is created, planned for this month only."}
      </p>
      {error && <p className="text-xs text-rose-500">{error}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={busy || !valid}>
          {busy ? "Saving…" : "Add"}
        </Button>
        <Button type="button" variant="secondary" disabled={busy} onClick={close}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
