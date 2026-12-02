import { useState } from "react";
import { Button } from "./ui";

// A destructive bulk action behind two clicks: the first only asks, the second
// does it. Cancel is always next to it, and nothing happens on a stray click.
export default function ConfirmButton({
  label,
  question,
  onConfirm,
}: {
  label: string;
  question: string;
  onConfirm: () => Promise<void>;
}) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  if (!asking) {
    return (
      <Button variant="secondary" onClick={() => setAsking(true)}>
        {label}
      </Button>
    );
  }

  return (
    <div className="flex items-center gap-2 flex-wrap justify-end">
      <span className="text-xs text-stone-500">{question}</span>
      <Button
        variant="danger"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onConfirm();
          } finally {
            setBusy(false);
            setAsking(false);
          }
        }}
      >
        {busy ? "Working…" : "Yes"}
      </Button>
      <Button variant="secondary" disabled={busy} onClick={() => setAsking(false)}>
        Cancel
      </Button>
    </div>
  );
}
