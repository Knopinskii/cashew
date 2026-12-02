import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Card } from "../components/ui";
import { finishBankConnection } from "../services/api/banking.api";
import { describeError } from "../services/api/errors";

/** Where the bank sends the person back to, with a one-time code in the URL. */
export default function BankCallback() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [noAccounts, setNoAccounts] = useState("");
  // The code can be used exactly once. In development React runs effects twice
  // on purpose; without this guard the second call would burn the code and show
  // an error for a connection that actually succeeded.
  const started = useRef(false);

  const code = params.get("code");
  const state = params.get("state");
  // Computed, not set from an effect: it follows directly from the URL.
  const bankRefused = Boolean(params.get("error")) || !code || !state;

  useEffect(() => {
    if (bankRefused || started.current) return;
    started.current = true;

    finishBankConnection(code!, state!)
      .then((connection) => {
        // A bank can approve the connection and still share nothing; saying so
        // here beats landing on a page that looks connected but is empty.
        if (connection.accounts.length === 0) {
          setNoAccounts(connection.aspsp_name);
        } else {
          navigate("/bank", { replace: true });
        }
      })
      .catch((err) =>
        setError(describeError(err, "Could not finish connecting the bank.")),
      );
  }, [bankRefused, code, state, navigate]);

  const shownError = bankRefused
    ? "The bank did not confirm the connection."
    : error;

  return (
    <div className="min-h-screen bg-stone-50 flex items-center justify-center px-6">
      <Card className="w-full max-w-sm p-8 text-center">
        {noAccounts ? (
          <>
            <h1 className="text-lg font-semibold text-stone-900 mb-1">
              No account shared
            </h1>
            <p className="text-sm text-stone-500 mb-5">
              {noAccounts} accepted the connection but did not share any
              account. Connect again and tick the account you want to use at
              the bank's step.
            </p>
            <Link to="/bank" className="text-sm font-medium text-amber-700">
              Back to bank settings
            </Link>
          </>
        ) : shownError ? (
          <>
            <h1 className="text-lg font-semibold text-stone-900 mb-1">
              Connection failed
            </h1>
            <p className="text-sm text-rose-500 mb-5">{shownError}</p>
            <Link to="/bank" className="text-sm font-medium text-amber-700">
              Back to bank settings
            </Link>
          </>
        ) : (
          <p className="text-sm text-stone-400">Finishing the connection…</p>
        )}
      </Card>
    </div>
  );
}
