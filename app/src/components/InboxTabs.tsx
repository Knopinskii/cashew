import { Link, useLocation } from "react-router-dom";
import { useInboxStore } from "../store/useInboxStore";

const tabs = [
  { label: "Bank", path: "/bank" },
  { label: "Inbox", path: "/inbox" },
  { label: "Remembered", path: "/rules" },
];

// One section: how the bank is connected, what it sent, and which names are
// booked by themselves. Every page of it shows these tabs.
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
