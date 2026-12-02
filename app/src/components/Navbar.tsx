import { useEffect, useState, useRef } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Button } from "./ui";
import { getWallets } from "../services/api/wallet.api";
import { useWalletStore } from "../store/useWalletStore";
import { useInboxStore } from "../store/useInboxStore";
import { signOut } from "../services/api/session";

const navItems = [
  { label: "Transactions", short: "List", path: "/dashboard" },
  { label: "Report", short: "Report", path: "/report" },
  { label: "Plan", short: "Plan", path: "/plan" },
  { label: "Inbox", short: "Inbox", path: "/inbox" },
  { label: "Settings", short: "Settings", path: "/settings" },
];

// The bank page belongs to the Inbox section, so Inbox stays lit there.
function isActivePath(itemPath: string, pathname: string) {
  return itemPath === "/inbox"
    ? pathname === "/inbox" || pathname === "/bank"
    : pathname === itemPath;
}

export default function Navbar() {
  const location = useLocation();
  const navigate = useNavigate();

  const wallets = useWalletStore((s) => s.wallets);
  const setWallets = useWalletStore((s) => s.setWallets);
  const updateActiveWallet = useWalletStore((s) => s.updateActiveWallet);
  const activeWallet = useWalletStore((s) => s.activeWallet);

  const inboxCount = useInboxStore((s) => s.pending + s.toCheck);
  const refreshInbox = useInboxStore((s) => s.refresh);

  useEffect(() => {
    void refreshInbox();
  }, [refreshInbox]);

  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getWallets().then((data) => {
      setWallets(data);

      // The active wallet is persisted, so it outlives the data it points at:
      // after the move from SQLite to Postgres the stored id belonged to a
      // wallet that no longer existed. Nothing noticed, because the old guard
      // only filled in a missing wallet and never questioned a present one.
      //
      // The failure was quiet in the worst way. A <select> whose value matches
      // none of its options displays the first one, so the form showed a real
      // wallet while submitting a dead id, and every list was filtered by a
      // wallet with no rows.
      //
      // Read from the store rather than the closure: this effect runs once on
      // mount, and the captured value would be the one from first render.
      const active = useWalletStore.getState().activeWallet;
      if (!data.some((wallet) => String(wallet.id) === String(active))) {
        updateActiveWallet(data[0]?.id ?? null);
      }
    });
  }, [setWallets, updateActiveWallet]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(e.target as Node)
      ) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  async function handleLogout() {
    await signOut();
    navigate("/login");
  }

  const activeWalletObj = wallets.find((w) => w.id === activeWallet);

  return (
    <>
      <div className="bg-white border-b border-stone-100 px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0 md:w-40">
          <span className="text-lg font-semibold text-stone-900 tracking-tight shrink-0">
            Cashew
          </span>
          {activeWalletObj && (
            <div className="relative min-w-0" ref={dropdownRef}>
              <span className="text-stone-200 mr-1">·</span>
              <span
                onClick={() => setIsOpen((prev) => !prev)}
                className="text-sm text-stone-400 hover:text-stone-600 transition-colors cursor-pointer"
              >
                {activeWalletObj.name} ▾
              </span>
              {isOpen && (
                <div className="absolute top-7 left-0 bg-white border border-stone-100 rounded-xl shadow-md py-1 min-w-32 z-50">
                  {wallets.map((wallet) => (
                    <button
                      key={wallet.id}
                      onClick={() => {
                        updateActiveWallet(wallet.id);
                        setIsOpen(false);
                      }}
                      className={`w-full text-left px-4 py-2 text-sm transition-colors ${
                        wallet.id === activeWallet
                          ? "text-amber-700 bg-amber-50"
                          : "text-stone-600 hover:bg-stone-50"
                      }`}
                    >
                      {wallet.name}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Desktop navigation. On phones these move to the bottom bar below. */}
        <div className="hidden md:flex items-center gap-0.5">
          {navItems.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              className={`px-4 py-2 text-sm font-medium rounded-2xl transition-colors ${
                isActivePath(item.path, location.pathname)
                  ? "bg-amber-50 text-amber-700"
                  : "text-stone-400 hover:text-stone-700 hover:bg-stone-50"
              }`}
            >
              {item.label}
              {item.path === "/inbox" && inboxCount > 0 && (
                <span className="ml-1.5 inline-flex items-center justify-center min-w-5 px-1.5 text-[10px] font-semibold text-white bg-amber-600 rounded-full">
                  {inboxCount}
                </span>
              )}
            </Link>
          ))}
        </div>

        <div className="md:w-40 flex justify-end shrink-0">
          <Button variant="secondary" onClick={handleLogout}>
            Logout
          </Button>
        </div>
      </div>

      {/* Mobile tab bar: thumb-reachable, and the pattern people already know
          from native apps. pb-[env(safe-area-inset-bottom)] keeps it clear of
          the iPhone home indicator. */}
      <nav className="md:hidden fixed bottom-0 left-0 right-0 z-40 bg-white border-t border-stone-100 flex pb-[env(safe-area-inset-bottom)]">
        {navItems.map((item) => {
          const isActive = isActivePath(item.path, location.pathname);
          return (
            <Link
              key={item.path}
              to={item.path}
              className={`flex-1 py-3 text-center text-xs font-medium transition-colors ${
                isActive
                  ? "text-amber-700"
                  : "text-stone-400 hover:text-stone-600"
              }`}
            >
              <span
                className={`block w-6 h-0.5 mx-auto mb-1.5 rounded-full ${
                  isActive ? "bg-amber-500" : "bg-transparent"
                }`}
              />
              {item.short}
              {item.path === "/inbox" && inboxCount > 0 && (
                <span className="ml-1 inline-flex items-center justify-center min-w-4 px-1 text-[9px] font-semibold text-white bg-amber-600 rounded-full align-middle">
                  {inboxCount}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
    </>
  );
}
