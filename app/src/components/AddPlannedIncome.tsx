import { useState } from "react";
import { Button } from "./ui";
import { createIncomeCategory } from "../services/api/income.api";
import { setMonthIncome } from "../services/api/stats.api";
import { describeError } from "../services/api/errors";
import type { IncomeSource } from "../types";

const field =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400";

// Expect money that is not planned yet. The name picks an existing income
// category or creates one; the checkbox says whether the amount repeats.
export default function AddPlannedIncome({
  sources,
  month,
  year,
  money,
  onChanged,
}: {
  sources: IncomeSource[];
  month: number;
  year: number;
  money: (value: number) => string;
  onChanged: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [everyMonth, setEveryMonth] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const wanted = name.trim().toLowerCase();
  const existing = sources.find((s) => s.name.toLowerCase() === wanted);
  const number = Number(amount.replace(",", "."));
  const valid = wanted !== "" && Number.isFinite(number) && number > 0;

  function close() {
    setOpen(false);
    setName("");
    setAmount("");
    setEveryMonth(false);
    setError("");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError("");
    try {
      const id = existing?.id ?? (await createIncomeCategory(name.trim())).id;
      await setMonthIncome({
        category: id,
        month,
        year,
        amount: Math.round(number * 100) / 100,
        every_month: everyMonth,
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
      <button className="text-xs font-medium text-amber-700" onClick={() => setOpen(true)}>
        + Planned income
      </button>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-2 rounded-2xl bg-stone-50 p-3">
      <div className="flex flex-wrap gap-2">
        <input
          autoFocus
          aria-label="Income name"
          placeholder="Name, e.g. Tax refund"
          list="plan-income-sources"
          maxLength={30}
          className={`${field} flex-1 min-w-40`}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <datalist id="plan-income-sources">
          {sources.map((s) => (
            <option key={s.id} value={s.name} />
          ))}
        </datalist>
        <input
          aria-label="Income amount"
          placeholder="Amount"
          inputMode="decimal"
          className={`${field} w-28`}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
        />
      </div>
      <label className="flex items-center gap-2 text-xs text-stone-500">
        <input
          type="checkbox"
          checked={everyMonth}
          onChange={(e) => setEveryMonth(e.target.checked)}
        />
        Save for the next months
      </label>
      <p className="text-xs text-stone-400">
        {existing?.planned
          ? `${existing.name} already expects ${money(existing.planned)} this month. Saving replaces it.`
          : existing
            ? "Uses the existing income category."
            : wanted
              ? "A new income category will be created."
              : "Pick a category or type a new name."}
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
