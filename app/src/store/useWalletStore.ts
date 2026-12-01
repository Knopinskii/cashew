import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Wallet } from "../types";

const now = new Date();

interface WalletStore {
  activeWallet: string | null;
  // null when the account has no wallets, or when the stored one is gone.
  updateActiveWallet: (id: string | null) => void;
  wallets: Wallet[];
  setWallets: (wallets: Wallet[]) => void;
  month: number;
  year: number;
  setMonth: (month: number) => void;
  setYear: (year: number) => void;
}

export const useWalletStore = create<WalletStore>()(
  persist(
    (set) => ({
      activeWallet: null,
      wallets: [],
      month: now.getMonth() + 1,
      year: now.getFullYear(),
      updateActiveWallet: (id) => set({ activeWallet: id }),
      setWallets: (wallets) => set({ wallets }),
      setMonth: (month) => set({ month }),
      setYear: (year) => set({ year }),
    }),
    {
      name: "wallet-store",
      // The period is not remembered: every visit starts on the current
      // month. Persisting it left the app stuck on whichever month was open
      // last, so a new month began on last month's numbers.
      partialize: (state) => ({
        activeWallet: state.activeWallet,
        wallets: state.wallets,
      }),
      // partialize alone is not enough: what is already stored in browsers
      // still holds month and year, and the default merge would apply them.
      merge: (persisted, current) => {
        const saved = (persisted ?? {}) as Partial<WalletStore>;
        return {
          ...current,
          activeWallet: saved.activeWallet ?? current.activeWallet,
          wallets: saved.wallets ?? current.wallets,
        };
      },
    }
  )
);
