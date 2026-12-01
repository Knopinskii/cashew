import { Link } from "react-router-dom";
import { Card } from "../components/ui";

const REPO = "https://github.com/Knopinskii/cashew";

const SECTIONS: { title: string; body: string[] }[] = [
  {
    title: "Who runs this",
    body: [
      "Cashew is a personal finance tracker built and run by Vladimir Knopinskii in Finland. It is a small project, not a company, and today it is used by its author.",
    ],
  },
  {
    title: "What is stored",
    body: [
      "Your email address, username and a hashed password (the password itself is never stored).",
      "What you enter: wallets, categories, expenses and incomes.",
      "If you connect a bank: the bank accounts you choose to share (name, currency) and their booked transactions (date, amount, counterparty name, payment description, merchant category). Pending transactions are not imported.",
    ],
  },
  {
    title: "How bank data arrives",
    body: [
      "Bank access goes through Enable Banking, a regulated account information service provider supervised by the Finnish Financial Supervisory Authority. You sign in at your own bank; Cashew never sees your bank credentials.",
      "The consent lasts for a limited period set by the bank (up to about 180 days) and can be ended at any time. Cashew only reads: it cannot move money.",
    ],
  },
  {
    title: "Where it lives and who else sees it",
    body: [
      "The database runs on a server at UpCloud (United Kingdom). The website is served by Cloudflare. Crashes are reported to Sentry (EU region) without request contents, headers, cookies or user details.",
      "Nothing is sold, used for advertising or shared with anyone beyond these providers, and your bank data is used only to show it back to you.",
    ],
  },
  {
    title: "Cookies",
    body: [
      "One cookie, set when you sign in, keeps you signed in. It is not readable by scripts on the page and is not used for tracking. There are no analytics or advertising cookies.",
    ],
  },
  {
    title: "How long it is kept",
    body: [
      "Until you ask for it to be deleted. Daily recovery backups are kept for 14 days, so deleted data can remain in them for up to that long.",
    ],
  },
  {
    title: "Your rights",
    body: [
      "You can ask to see, correct or delete your data, or end a bank connection, at any time.",
    ],
  },
];

export default function Privacy() {
  return (
    <div className="min-h-screen bg-stone-50 text-stone-800">
      <div className="border-b border-stone-100 bg-white">
        <div className="max-w-3xl mx-auto px-6 py-4 flex items-center justify-between">
          <Link to="/" className="text-lg font-semibold text-stone-900 tracking-tight">
            Cashew
          </Link>
        </div>
      </div>

      <div className="max-w-2xl mx-auto px-6 py-10 pb-16 space-y-4">
        <h1 className="text-2xl font-semibold text-stone-900 tracking-tight">
          Privacy policy
        </h1>
        <p className="text-sm text-stone-400">Last updated 1 December 2026</p>

        {SECTIONS.map((s) => (
          <Card key={s.title}>
            <div className="px-5 py-4 space-y-2">
              <h2 className="text-sm font-semibold text-stone-900">{s.title}</h2>
              {s.body.map((p) => (
                <p key={p} className="text-sm text-stone-600 leading-relaxed">
                  {p}
                </p>
              ))}
            </div>
          </Card>
        ))}

        <Card>
          <div className="px-5 py-4 space-y-2">
            <h2 className="text-sm font-semibold text-stone-900">Contact</h2>
            <p className="text-sm text-stone-600 leading-relaxed">
              Questions or requests: open an issue at{" "}
              <a
                href={REPO}
                target="_blank"
                rel="noreferrer"
                className="font-medium text-amber-700 hover:text-amber-800"
              >
                github.com/Knopinskii/cashew
              </a>
              .
            </p>
          </div>
        </Card>
      </div>
    </div>
  );
}
