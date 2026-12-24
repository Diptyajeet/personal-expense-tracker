import { useEffect, useRef, useState } from "react";
import { compact, isoDate, money, monthName, type Totals } from "./api";

/** Tracks an element's width so charts draw at real pixel size on any screen. */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

function scale(largest: number, ticks = 4) {
  const raw = Math.max(largest, 40000) / ticks;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((n) => n >= raw)!;
  const max = step * Math.max(1, Math.ceil(largest / step));
  return { max, steps: Array.from({ length: Math.round(max / step) + 1 }, (_, i) => i * step) };
}

/** Running total of spending, against last month and the budget. */
export function PaceChart({ month, daily, previous, budget }: {
  month: string; daily: number[]; previous: number[]; budget: number;
}) {
  const [ref, W] = useWidth();
  const [day, setDay] = useState<number | null>(null);
  const H = 240, left = 44, top = 20, base = H - 26;
  const today = isoDate();
  const shown = month < today.slice(0, 7) ? daily.length : month === today.slice(0, 7) ? Number(today.slice(8)) : 0;
  const now = daily.slice(0, shown);
  const days = Math.max(daily.length, previous.length);
  const { max, steps } = scale(Math.max(budget, ...now, ...previous));
  const x = (d: number) => left + ((d - 1) / (days - 1)) * (W - left - 6);
  const y = (v: number) => base - (v / max) * (base - top);
  const path = (values: number[]) => values.map((v, i) => `${i ? "L" : "M"}${x(i + 1)} ${y(v)}`).join("");
  const line = path(now);
  const at = day ?? 0;

  const move = (clientX: number) => {
    const box = ref.current!.getBoundingClientRect();
    const d = Math.round(((clientX - box.left - left) / (W - left - 6)) * (days - 1)) + 1;
    setDay(Math.max(1, Math.min(days, d)));
  };
  return (
    <figure>
      <figcaption className="legend">
        {shown > 0 && <span><i className="k1" />{monthName(month, true)}</span>}
        <span><i className="k0" />Previous month</span>
      </figcaption>
      <div className="chart" ref={ref}>
        {W > 0 && (
          <svg width={W} height={H} tabIndex={0} role="img"
            aria-label={`Spending so far ${money(now.at(-1) ?? 0)}. Previous month ended at ${money(previous.at(-1) ?? 0)}. Use the arrow keys to read each day.`}
            onPointerMove={(e) => move(e.clientX)} onPointerDown={(e) => move(e.clientX)}
            onPointerLeave={() => setDay(null)} onBlur={() => setDay(null)}
            onKeyDown={(e) => {
              const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
              if (by) { e.preventDefault(); setDay(Math.max(1, Math.min(days, (day ?? (shown || 1)) + by))); }
            }}>
            {steps.map((v) => <g key={v}><line className="grid" x1={left} x2={W} y1={y(v)} y2={y(v)} />
              <text x={left - 8} y={y(v) + 4} textAnchor="end">{compact(v)}</text></g>)}
            {[1, 8, 15, 22, 29].filter((d) => d <= days).map((d) => <text key={d} x={x(d)} y={H - 6} textAnchor="middle">{d}</text>)}
            {budget > 0 && <><line className="limit" x1={left} x2={W} y1={y(budget)} y2={y(budget)} />
              <text className="limit-label" x={left + 6} y={y(budget) - 6}>Budget {money(budget)}</text></>}
            <path className="was" d={path(previous)} />
            {shown > 0 && <>
              <path className="area" d={`${line}L${x(shown)} ${base}L${x(1)} ${base}Z`} />
              <path className="now" d={line} />
              <circle cx={x(shown)} cy={y(now[shown - 1])} r="5" />
            </>}
            {day && <line className="cross" x1={x(at)} x2={x(at)} y1={top} y2={base} />}
          </svg>
        )}
        {day && <div className="tip" style={{ left: Math.max(0, Math.min(W - 170, x(at) + (x(at) > W / 2 ? -182 : 12))) }}>
          <b>Day {at}</b>
          {now[at - 1] != null && <span>This month <em>{money(now[at - 1])}</em></span>}
          {previous[at - 1] != null && <span>Previous <em>{money(previous[at - 1])}</em></span>}
          {budget > 0 && <span>Budget <em>{money(budget)}</em></span>}
        </div>}
      </div>
    </figure>
  );
}

/** Income and expenses for each month. */
export function TrendChart({ trend }: { trend: Totals[] }) {
  const [ref, W] = useWidth();
  const [on, setOn] = useState<number | null>(null);
  const H = 200, left = 44, top = 8, base = H - 26;
  const { max, steps } = scale(Math.max(...trend.flatMap((t) => [t.income, t.expense])));
  const y = (v: number) => base - (v / max) * (base - top);
  const band = (W - left) / trend.length;
  const bar = Math.max(4, Math.min(18, band / 2 - 4));
  const mid = (i: number) => left + band * (i + 0.5);
  const column = (x: number, v: number, name: string) => {
    const h = base - y(v), r = Math.min(4, h, bar / 2);
    return v > 0 && <path className={name} d={`M${x} ${base}v${r - h}q0 ${-r} ${r} ${-r}h${bar - 2 * r}q${r} 0 ${r} ${r}v${h - r}z`} />;
  };
  return (
    <figure>
      <figcaption className="legend"><span><i className="k1" />Income</span><span><i className="k2" />Expenses</span></figcaption>
      <div className="chart" ref={ref}>
        {W > 0 && <svg width={W} height={H}>
          {steps.map((v) => <g key={v}><line className="grid" x1={left} x2={W} y1={y(v)} y2={y(v)} />
            <text x={left - 8} y={y(v) + 4} textAnchor="end">{compact(v)}</text></g>)}
          {trend.map((t, i) => <g key={t.month}>
            {column(mid(i) - bar - 1, t.income, "b1")}{column(mid(i) + 1, t.expense, "b2")}
            <text x={mid(i)} y={H - 6} textAnchor="middle">{band < 36 ? monthName(t.month, true)[0] : monthName(t.month, true)}</text>
            <rect className="hit" x={left + band * i} y={top} width={band} height={base - top} tabIndex={0} role="img"
              aria-label={`${monthName(t.month)}: income ${money(t.income)}, expenses ${money(t.expense)}`}
              onPointerEnter={() => setOn(i)} onPointerLeave={() => setOn(null)} onFocus={() => setOn(i)} onBlur={() => setOn(null)} />
          </g>)}
        </svg>}
        {on !== null && <div className="tip" style={{ left: Math.max(0, Math.min(W - 170, mid(on) + (on >= trend.length / 2 ? -200 : 30))) }}>
          <b>{monthName(trend[on].month)}</b>
          <span>Income <em>{money(trend[on].income)}</em></span>
          <span>Expenses <em>{money(trend[on].expense)}</em></span>
        </div>}
      </div>
      <details>
        <summary>Show as a table</summary>
        <table><thead><tr><th>Month</th><th>Income</th><th>Expenses</th></tr></thead>
          <tbody>{trend.map((t) => <tr key={t.month}><th>{monthName(t.month)}</th><td>{money(t.income)}</td><td>{money(t.expense)}</td></tr>)}</tbody></table>
      </details>
    </figure>
  );
}
