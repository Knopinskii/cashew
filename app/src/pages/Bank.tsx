import { useCallback, useEffect, useState } from "react";
import { Button, Card } from "../components/ui";
import Navbar from "../components/Navbar";
import InboxTabs from "../components/InboxTabs";
import RulesCard from "../components/RulesCard";
import { ErrorState, SettingsSkeleton } from "../components/StateViews";
import {
  getBankConnections,
  getBanks,
  getMerchantRules,
  removeBankConnection,
  setAccountWallet,
  startBankConnection,
  syncAccount,
} from "../services/api/banking.api";
import { getWallets } from "../services/api/wallet.api";
import { describeError } from "../services/api/errors";
import type { BankAccount, BankConnection, MerchantRule, Wallet } from "../types";

const COUNTRY = "FI";

const selectClass =
  "border border-stone-200 rounded-2xl px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-amber-400";

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function timeAgo(iso: string) {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return formatDate(iso);
}

// What a person wants to know at a glance: is this account working?
function accountStatus(account: BankAccount, expired: boolean) {
  if (expired) return { dot: "bg-rose-500", text: "Connection expired" };
  if (!account.wallet)
    return { dot: "bg-amber-500", text: "Choose a wallet to start syncing" };
  return {
    dot: "bg-emerald-500",
    text: account.last_synced_at
      ? `Connected · synced ${timeAgo(account.last_synced_at)}`
      : "Connected · waiting for the first sync",
  };
}

export default function Bank() {
  const [connections, setConnections] = useState<BankConnection[]>([]);
  const [wallets, setWallets] = useState<Wallet[]>([]);
  const [rules, setRules] = useState<MerchantRule[]>([]);
  const [banks, setBanks] = useState<string[]>([]);
  const [bank, setBank] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [connectError, setConnectError] = useState("");
  const [connecting, setConnecting] = useState(false);
  // Per account: what the last sync said, or what went wrong.
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [syncing, setSyncing] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const [conns, ws, rs] = await Promise.all([
        getBankConnections(),
        getWallets(),
        getMerchantRules(),
      ]);
      setConnections(conns);
      setWallets(ws);
      setRules(rs);
    } catch (err) {
      setLoadError(describeError(err, "Could not load the bank settings."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    // The bank list comes from a third party and may be slow or down; it must
    // not block the rest of the page.
    getBanks(COUNTRY)
      .then((list) => {
        const names = list.map((b) => b.name);
        setBanks(names);
        setBank(names.includes("Mock ASPSP") ? "Mock ASPSP" : (names[0] ?? ""));
      })
      .catch((err) =>
        setConnectError(describeError(err, "Could not load the list of banks.")),
      );
  }, [load]);

  async function connect(name: string) {
    setConnecting(true);
    setConnectError("");
    try {
      const { url } = await startBankConnection(name, COUNTRY);
      window.location.assign(url);
    } catch (err) {
      setConnectError(describeError(err, "Could not start the connection."));
      setConnecting(false);
    }
  }

  async function chooseWallet(accountId: string, walletId: string) {
    setNotes((n) => ({ ...n, [accountId]: "" }));
    try {
      await setAccountWallet(accountId, walletId || null);
      await load();
    } catch (err) {
      setNotes((n) => ({
        ...n,
        [accountId]: describeError(err, "Could not save the wallet."),
      }));
    }
  }

  async function removeConnection(id: string) {
    try {
      await removeBankConnection(id);
      await load();
    } catch (err) {
      setConnectError(describeError(err, "Could not remove the connection."));
    }
  }

  async function reloadRules() {
    setRules(await getMerchantRules());
  }

  async function sync(accountId: string) {
    setSyncing(accountId);
    setNotes((n) => ({ ...n, [accountId]: "" }));
    try {
      const { new: added, auto_booked: booked } = await syncAccount(accountId);
      setNotes((n) => ({
        ...n,
        [accountId]: !added
          ? "Nothing new"
          : booked
            ? `${added} new: ${booked} added automatically (check them in the inbox), ${added - booked} waiting for a category`
            : `${added} new in your inbox`,
      }));
      await load();
    } catch (err) {
      setNotes((n) => ({
        ...n,
        [accountId]: describeError(err, "Could not sync this account."),
      }));
    } finally {
      setSyncing(null);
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
        ) : (
          <>
            <InboxTabs />

            {connections.map((c) => {
              const expired = c.status === "expired";
              return (
                <Card key={c.id}>
                  <div className="px-5 py-4 border-b border-stone-50 flex items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-semibold text-stone-900">
                        {c.aspsp_name}
                      </h2>
                      <p
                        className={`text-xs mt-0.5 ${expired ? "text-rose-500" : "text-stone-400"}`}
                      >
                        {expired ? "Expired" : "Active"} · valid until{" "}
                        {formatDate(c.valid_until)}
                      </p>
                    </div>
                    {expired && (
                      <Button
                        variant="secondary"
                        disabled={connecting}
                        onClick={() => connect(c.aspsp_name)}
                      >
                        Connect again
                      </Button>
                    )}
                  </div>
                  {c.accounts.length === 0 && (
                    <div className="px-5 py-4 space-y-3">
                      <p className="text-sm text-stone-600">
                        {c.aspsp_name} approved the connection but did not share
                        any account. Connect again and, at the bank, tick the
                        account you want to share (an ordinary payment or
                        current account).
                      </p>
                      <div className="flex gap-2">
                        <Button
                          disabled={connecting}
                          onClick={() => connect(c.aspsp_name)}
                        >
                          Connect again
                        </Button>
                        <Button
                          variant="secondary"
                          onClick={() => removeConnection(c.id)}
                        >
                          Remove
                        </Button>
                      </div>
                    </div>
                  )}
                  <div className="divide-y divide-stone-50">
                    {c.accounts.map((a) => {
                      const status = accountStatus(a, expired);
                      return (
                      <div key={a.id} className="px-5 py-4 space-y-3">
                        <div className="flex items-center justify-between gap-3">
                          <div className="min-w-0">
                            <p className="text-sm text-stone-800">
                              {a.name || "Account"}{" "}
                              <span className="text-stone-400">{a.currency}</span>
                            </p>
                            <p className="text-xs text-stone-500 mt-0.5 flex items-center gap-1.5">
                              <span
                                className={`inline-block w-2 h-2 rounded-full ${status.dot}`}
                                aria-hidden
                              />
                              {status.text}
                            </p>
                          </div>
                          <Button
                            variant="secondary"
                            disabled={syncing === a.id || expired || !a.wallet}
                            onClick={() => sync(a.id)}
                          >
                            {syncing === a.id ? "Syncing…" : "Sync now"}
                          </Button>
                        </div>
                        <div className="flex items-center gap-2">
                          <label className="text-xs text-stone-400">
                            Goes to wallet
                          </label>
                          <select
                            className={selectClass}
                            value={a.wallet ?? ""}
                            onChange={(e) => chooseWallet(a.id, e.target.value)}
                          >
                            <option value="">Not chosen</option>
                            {wallets
                              .filter(
                                (w) => !a.currency || w.currency === a.currency,
                              )
                              .map((w) => (
                              <option key={w.id} value={w.id}>
                                {w.name}
                              </option>
                            ))}
                          </select>
                        </div>
                        {a.wallet && !expired && (
                          <p className="text-xs text-stone-400">
                            Updates by itself four times a day. Press Sync now
                            to fetch it sooner.
                          </p>
                        )}
                        {notes[a.id] && (
                          <p className="text-xs text-stone-500">{notes[a.id]}</p>
                        )}
                      </div>
                      );
                    })}
                  </div>
                </Card>
              );
            })}

            <RulesCard rules={rules} onChanged={reloadRules} />

            <Card>
              <div className="px-5 py-4 space-y-3">
                <h2 className="text-sm font-semibold text-stone-900">
                  {connections.length ? "Connect another bank" : "Connect a bank"}
                </h2>
                {banks.length > 0 && (
                  <div className="flex items-center gap-2">
                    <select
                      className={`${selectClass} flex-1`}
                      value={bank}
                      onChange={(e) => setBank(e.target.value)}
                    >
                      {banks.map((name) => (
                        <option key={name} value={name}>
                          {name}
                        </option>
                      ))}
                    </select>
                    <Button
                      disabled={connecting || !bank}
                      onClick={() => connect(bank)}
                    >
                      {connecting ? "Opening…" : "Connect"}
                    </Button>
                  </div>
                )}
                {connectError && (
                  <p className="text-xs text-rose-500">{connectError}</p>
                )}
              </div>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
