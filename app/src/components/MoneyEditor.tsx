import { useState } from "react";
import { Button } from "./ui";
import { describeError } from "../services/api/errors";

const field =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400";

// A small inline form for one amount, optionally with a note.
export default function MoneyEditor({
  label,
  initial,
  initialNote,
  onSave,
  onCancel,
  onReset,
}: {
  label: string;
  initial: number | null;
  // Pass a string (even empty) to show the note field.
  initialNote?: string;
  onSave: (value: number, note: string) => Promise<void>;
  onCancel: () => void;
  onReset?: () => Promise<void>;
}) {
  const [value, setValue] = useState(initial === null ? "" : String(initial));
  const [note, setNote] = useState(initialNote ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(describeError(err, "Could not save."));
    } finally {
      setBusy(false);
    }
  }

  const number = Number(value.replace(",", "."));
  const valid = value.trim() !== "" && Number.isFinite(number) && number >= 0;

  return (
    <form
      className="space-y-2 w-full"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) void run(() => onSave(Math.round(number * 100) / 100, note));
      }}
    >
      <p className="text-xs text-stone-500">{label}</p>
      <div className="flex flex-wrap gap-2">
        <input
          autoFocus
          aria-label={label}
          inputMode="decimal"
          className={`${field} w-28`}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        {initialNote !== undefined && (
          <input
            aria-label="Note"
            placeholder="Note, e.g. insurance"
            maxLength={60}
            className={`${field} flex-1 min-w-32`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        )}
        <Button type="submit" disabled={busy || !valid}>
          Save
        </Button>
        <Button type="button" variant="secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </Button>
        {onReset && (
          <Button type="button" variant="secondary" disabled={busy} onClick={() => run(onReset)}>
            Use usual
          </Button>
        )}
      </div>
      {error && <p className="text-xs text-rose-500">{error}</p>}
    </form>
  );
}
