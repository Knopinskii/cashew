import { useSearchParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Stats } from "../types";

// Six hues checked together for colour-blind separation; past six a pie stops
// being readable, so the rest folds into one grey "Other" slice.
const COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"];
const OTHER_COLOR = "#a8a29e"; // stone-400
const SLICES = COLORS.length;

interface Slice {
  name: string;
  value: number;
  fill: string;
}

interface Props {
  categories: Stats[];
  money: (value: number) => string;
}

export default function SpendingChart({ categories, money }: Props) {
  // In the address like the tab itself, so a reload keeps the chosen chart.
  const [params, setParams] = useSearchParams();
  const kind = params.get("chart") === "bars" ? "bars" : "pie";

  // What each category really cost. `spent` would show Food at its limit and
  // count its excess a second time inside the remainder.
  const ranked = categories
    .filter((c) => c.actual_spent > 0)
    .map((c) => ({ name: c.category_name, value: c.actual_spent }))
    .sort((a, b) => b.value - a.value);
  const total = ranked.reduce((sum, c) => sum + c.value, 0);

  if (ranked.length === 0) {
    return (
      <div className="bg-white rounded-2xl border border-stone-200 p-6 text-center text-sm text-stone-500">
        Nothing spent this month yet.
      </div>
    );
  }

  // Seven slices fit as they are; only an eighth and more fold into Other,
  // otherwise "Other" would hold a single category and hide its name.
  const fold = ranked.length > SLICES + 1;
  const shown = fold ? ranked.slice(0, SLICES) : ranked;
  const rest = fold ? ranked.slice(SLICES) : [];
  const slices: Slice[] = shown.map((c, i) => ({
    ...c,
    fill: COLORS[i] ?? OTHER_COLOR,
  }));
  if (rest.length) {
    slices.push({
      name: `Other (${rest.length})`,
      value: rest.reduce((sum, c) => sum + c.value, 0),
      fill: OTHER_COLOR,
    });
  }

  const percent = (value: number) => `${Math.round((value / total) * 100)}%`;

  const choose = (next: "pie" | "bars") => {
    const p = new URLSearchParams(params);
    if (next === "bars") p.set("chart", "bars");
    else p.delete("chart");
    setParams(p, { replace: true });
  };

  return (
    <div className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-6 space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-stone-800">Spending by category</h2>
          <p className="text-xs text-stone-500">What each category really cost</p>
        </div>
        <div className="flex gap-1 p-1 bg-stone-100 rounded-xl shrink-0">
          {(["pie", "bars"] as const).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => choose(k)}
              aria-pressed={kind === k}
              className={`px-3 py-1 text-xs font-medium rounded-lg transition-colors ${
                kind === k
                  ? "bg-white text-amber-700 shadow-sm"
                  : "text-stone-500 hover:text-stone-700"
              }`}
            >
              {k === "pie" ? "Pie" : "Bars"}
            </button>
          ))}
        </div>
      </div>

      {kind === "pie" ? (
        <>
          <div className="relative h-56">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={slices}
                  dataKey="value"
                  nameKey="name"
                  innerRadius="62%"
                  outerRadius="95%"
                  paddingAngle={1}
                  stroke="#ffffff"
                  strokeWidth={2}
                  isAnimationActive={false}
                >
                  {slices.map((s) => (
                    <Cell key={s.name} fill={s.fill} />
                  ))}
                </Pie>
                <Tooltip
                  content={({ active, payload }) => {
                    const item = payload?.[0];
                    if (!active || !item) return null;
                    const value = Number(item.value);
                    return (
                      <div className="bg-white border border-stone-200 rounded-lg shadow-sm px-3 py-2 text-xs">
                        <div className="font-medium text-stone-800">{item.name}</div>
                        <div className="text-stone-600 tabular-nums">
                          {money(value)} · {percent(value)}
                        </div>
                      </div>
                    );
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
            {/* The total in the hole, so the slices have a whole to be part of. */}
            <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
              <span className="text-xs text-stone-500">Spent</span>
              <span className="text-lg font-semibold text-stone-800 tabular-nums">
                {money(total)}
              </span>
            </div>
          </div>

          {/* The list carries the names and figures: several of these hues are
              too light to stand alone against white, so colour is never the only
              way to tell slices apart. */}
          <ul className="space-y-1.5">
            {slices.map((s) => (
              <li key={s.name} className="flex items-center gap-2 text-sm">
                <span
                  className="w-2.5 h-2.5 rounded-full shrink-0"
                  style={{ backgroundColor: s.fill }}
                  aria-hidden
                />
                <span className="flex-1 min-w-0 truncate text-stone-700">{s.name}</span>
                <span className="text-stone-500 tabular-nums w-10 text-right">
                  {percent(s.value)}
                </span>
                <span className="font-medium text-stone-800 tabular-nums w-24 text-right">
                  {money(s.value)}
                </span>
              </li>
            ))}
          </ul>
          {rest.length > 0 && (
            <p className="text-xs text-stone-500">
              Other: {rest.map((c) => c.name).join(", ")}
            </p>
          )}
        </>
      ) : (
        // Bars need no folding: every category gets its own row, largest first.
        <div style={{ height: ranked.length * 36 + 8 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={ranked}
              layout="vertical"
              margin={{ top: 4, right: 76, bottom: 4, left: 0 }}
              barCategoryGap={8}
            >
              <XAxis type="number" hide domain={[0, "dataMax"]} />
              <YAxis
                type="category"
                dataKey="name"
                width={88}
                tickLine={false}
                axisLine={false}
                tick={{ fontSize: 12, fill: "#57534e" }}
              />
              <Tooltip
                cursor={{ fill: "#f5f5f4" }}
                content={({ active, payload }) => {
                  const item = payload?.[0];
                  if (!active || !item) return null;
                  const value = Number(item.value);
                  return (
                    <div className="bg-white border border-stone-200 rounded-lg shadow-sm px-3 py-2 text-xs">
                      <div className="font-medium text-stone-800">{item.payload.name}</div>
                      <div className="text-stone-600 tabular-nums">
                        {money(value)} · {percent(value)}
                      </div>
                    </div>
                  );
                }}
              />
              <Bar
                dataKey="value"
                fill="#f59e0b"
                radius={[0, 4, 4, 0]}
                isAnimationActive={false}
              >
                <LabelList
                  dataKey="value"
                  position="right"
                  formatter={(v) => money(Number(v))}
                  style={{ fontSize: 12, fill: "#44403c" }}
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
