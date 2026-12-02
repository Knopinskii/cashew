import { Link, useLocation } from "react-router-dom";
import { useInboxStore } from "../store/useInboxStore";

const tabs = [
  { label: "Inbox", path: "/inbox" },
  { label: "Bank", path: "/bank" },
];

// Inbox and Bank are one section: what the bank sent, and how it is connected.
// Both pages show these tabs, so neither is a button you have to hunt for.
export default function InboxTabs() {
  const { pathname } = useLocation();
  const count = useInboxStore((s) => s.pending + s.toCheck);

  return (
    <div className="flex gap-1 p-1 bg-stone-100 rounded-2xl w-fit">
      {tabs.map((tab) => {
        const active = pathname === tab.path;
        return (
          <Link
            key={tab.path}
            to={tab.path}
            aria-current={active ? "page" : undefined}
            className={`px-4 py-1.5 text-sm font-medium rounded-xl transition-colors ${
              active
                ? "bg-white text-amber-700 shadow-sm"
                : "text-stone-500 hover:text-stone-700"
            }`}
          >
            {tab.label}
            {tab.path === "/inbox" && count > 0 && (
              <span className="ml-1.5 inline-flex items-center justify-center min-w-5 px-1.5 text-[10px] font-semibold text-white bg-amber-600 rounded-full">
                {count}
              </span>
            )}
          </Link>
        );
      })}
    </div>
  );
}
