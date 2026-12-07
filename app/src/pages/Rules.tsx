import { useCallback, useEffect, useState } from "react";
import Navbar from "../components/Navbar";
import InboxTabs from "../components/InboxTabs";
import RulesCard from "../components/RulesCard";
import { ErrorState, SettingsSkeleton } from "../components/StateViews";
import { getMerchantRules } from "../services/api/banking.api";
import { describeError } from "../services/api/errors";
import type { MerchantRule } from "../types";

// The remembered names, on a tab of their own: the list only grows, and on the
// bank page it pushed everything else down.
export default function Rules() {
  const [rules, setRules] = useState<MerchantRule[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      setRules(await getMerchantRules());
    } catch (err) {
      setLoadError(describeError(err, "Could not load the remembered names."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function reload() {
    setRules(await getMerchantRules());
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
        ) : (
          <RulesCard rules={rules} onChanged={reload} />
        )}
      </div>
    </div>
  );
}
