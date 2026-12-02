import { create } from "zustand";
import { getInboxSummary } from "../services/api/banking.api";

/** How many things need the user in the bank inbox: rows waiting for a category
 *  plus rows a remembered name booked by itself that nobody has looked at. The
 *  navbar badge reads it; pages that change those numbers call refresh().
 *  Not persisted: it is always re-read from the server. */
interface InboxStore {
  pending: number;
  toCheck: number;
  refresh: () => Promise<void>;
}

export const useInboxStore = create<InboxStore>()((set) => ({
  pending: 0,
  toCheck: 0,
  refresh: async () => {
    try {
      const summary = await getInboxSummary();
      set({ pending: summary.pending, toCheck: summary.to_check });
    } catch {
      // A badge that fails to update is not worth an error message.
    }
  },
}));
