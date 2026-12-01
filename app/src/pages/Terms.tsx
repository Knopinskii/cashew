import { Link } from "react-router-dom";
import { Card } from "../components/ui";

const REPO = "https://github.com/Knopinskii/cashew";

const SECTIONS: { title: string; body: string[] }[] = [
  {
    title: "What Cashew is",
    body: [
      "Cashew is a personal finance tracker: wallets, spending limits, reports and, optionally, a read-only import of your own bank transactions. It is a small personal project, not a company, and it is provided free of charge.",
    ],
  },
  {
    title: "Use it for your own money",
    body: [
      "Use Cashew only for your own accounts and data. Do not connect accounts that are not yours, and do not try to reach other people's data or to disrupt the service.",
    ],
  },
  {
    title: "Not financial advice",
    body: [
      "Reports, projections and summaries are arithmetic over the data you and your bank provide. They are not financial, tax or investment advice, and they can be wrong if the data is incomplete or a transaction is categorised incorrectly. Check important figures against your bank.",
    ],
  },
  {
    title: "Bank connections",
    body: [
      "Bank access is read-only and goes through Enable Banking under a consent you give at your own bank. You can end it at any time, and it expires on its own after the period your bank allows.",
    ],
  },
  {
    title: "No guarantees",
    body: [
      "The service is provided as it is, without promises of availability or that data will never be lost. It can change, be interrupted or be shut down. Keep your own records of anything you cannot afford to lose.",
      "To the extent the law allows, the author is not liable for losses that follow from using or not being able to use the service.",
    ],
  },
  {
    title: "Ending your use",
    body: [
      "You can stop at any time and ask for your data to be deleted. Access can be removed for misuse. How data is handled is described in the privacy policy.",
    ],
  },
  {
    title: "Law",
    body: ["These terms are governed by Finnish law."],
  },
];

export default function Terms() {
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
          Terms of use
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
              Questions: open an issue at{" "}
              <a
                href={REPO}
                target="_blank"
                rel="noreferrer"
                className="font-medium text-amber-700 hover:text-amber-800"
              >
                github.com/Knopinskii/cashew
              </a>
              . See also the{" "}
              <Link to="/privacy" className="font-medium text-amber-700 hover:text-amber-800">
                privacy policy
              </Link>
              .
            </p>
          </div>
        </Card>
      </div>
    </div>
  );
}
