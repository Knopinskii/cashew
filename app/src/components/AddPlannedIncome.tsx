import { useState } from "react";
import { Button } from "./ui";
import { createIncome, createIncomeCategory } from "../services/api/income.api";
import { setMonthIncome } from "../services/api/stats.api";
import { describeError } from "../services/api/errors";
import type { IncomeSource } from "../types";

const field =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400";

// Today inside the shown month, otherwise its first day.
function defaultDate(year: number, month: number) {
  const now = new Date();
  const day = now.getFullYear() === year && now.getMonth() + 1 === month ? now.getDate() : 1;
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

// Two different things, so the user says which: money that is expected (only
// the plan changes) or money that has arrived (a real income is recorded).
// Either way the name picks an existing income category or creates one.
export default function AddPlannedIncome({
  sources,
  wallet,
  month,
  year,
  money,
  onChanged,
}: {
  sources: IncomeSource[];
  wallet: string;
  month: number;
  year: number;
  money: (value: number) => string;
  onChanged: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [everyMonth, setEveryMonth] = useState(false);
  const [received, setReceived] = useState(false);
  const [date, setDate] = useState(() => defaultDate(year, month));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const wanted = name.trim().toLowerCase();
  const existing = sources.find((s) => s.name.toLowerCase() === wanted);
  const number = Number(amount.replace(",", "."));
  const now = new Date();
  // Money cannot have arrived in a month that has not started.
  const future = year * 12 + month > now.getFullYear() * 12 + now.getMonth() + 1;
  const valid =
    wanted !== "" && Number.isFinite(number) && number > 0 && (!received || date !== "");

  function close() {
    setOpen(false);
    setName("");
    setAmount("");
    setEveryMonth(false);
    setReceived(false);
    setDate(defaultDate(year, month));
    setError("");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError("");
    try {
      const id = existing?.id ?? (await createIncomeCategory(name.trim())).id;
      const value = Math.round(number * 100) / 100;
      if (received) {
        await createIncome({ category: id, amount: value.toFixed(2), note: "", date, wallet });
      } else {
        await setMonthIncome({
          category: id,
          month,
          year,
          amount: value,
          every_month: everyMonth,
        });
      }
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
        + Income
      </button>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-2 rounded-2xl bg-stone-50 p-3">
      <div className="flex gap-1 p-1 bg-stone-100 rounded-2xl w-fit" role="radiogroup">
        {[
          { value: false, label: "Expected" },
          { value: true, label: "Received" },
        ].map((option) => (
          <button
            key={option.label}
            type="button"
            role="radio"
            aria-checked={received === option.value}
            disabled={option.value && future}
            onClick={() => setReceived(option.value)}
            className={`px-4 py-1.5 text-xs font-medium rounded-xl disabled:text-stone-300 ${
              received === option.value ? "bg-white text-amber-700 shadow-sm" : "text-stone-500"
            }`}
          >
            {option.label}
          </button>
        ))}
      </div>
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
      {received ? (
        <>
          <label className="flex items-center gap-2 text-xs text-stone-500">
            Date
            <input
              type="date"
              className={field}
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </label>
          <p className="text-xs text-stone-400">
            Records a real income in this wallet. Money coming to a connected
            bank arrives by itself, so add here only what the bank will not show
            (cash, say), or it is counted twice.
          </p>
        </>
      ) : (
        <>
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
              : "Only the plan changes; nothing is recorded as received."}
          </p>
        </>
      )}
      {wanted !== "" && !existing && (
        <p className="text-xs text-stone-400">A new income category will be created.</p>
      )}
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
