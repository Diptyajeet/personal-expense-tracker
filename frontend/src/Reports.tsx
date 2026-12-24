import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { money, shiftMonth, thisMonth, useApi, type Totals } from "./api";
import { TrendChart } from "./charts";
import { Meter } from "./ui";

type Data = {
  months: Totals[]; income: number; expense: number; previous_income: number; previous_expense: number;
  categories: { category: string; total: number }[]; payees: { name: string; total: number; count: number }[]; oldest: string | null;
};

const change = (now: number, before: number) => {
  if (!before) return null;
  const percent = Math.round(((now - before) / before) * 100);
  return percent ? `${Math.abs(percent)}% ${percent > 0 ? "more" : "less"} than the year before` : "Same as the year before";
};

export function Reports() {
  const today = thisMonth();
  const startOf = (first: number) => `${Number(today.slice(5)) >= first ? today.slice(0, 4) : Number(today.slice(0, 4)) - 1}-${String(first).padStart(2, "0")}`;
  const [start, setStart] = useState(() => startOf(4));
  const data = useApi<Data>(`/reports?start=${start}`);
  if (!data) return null;
  const year = Number(start.slice(0, 4)), financial = start.endsWith("04");
  const full = shiftMonth(start, 11) < today;   // comparing part of a year with a whole one would mislead
  const kept = data.income - data.expense;
  const most = Math.max(data.categories[0]?.total ?? 0, 1);
  return (
    <>
      <div className="title"><h1>Reports</h1>
        <div className="actions">
          <select aria-label="Year type" className="small" value={financial ? 4 : 1} onChange={(e) => setStart(startOf(Number(e.target.value)))}>
            <option value={4}>April to March</option><option value={1}>January to December</option></select>
          <div className="month">
            <button className="icon" aria-label="Previous year" disabled={!data.oldest || start <= data.oldest} onClick={() => setStart(shiftMonth(start, -12))}><ChevronLeft size={20} /></button>
            <span aria-live="polite">{financial ? `${year}–${String(year + 1).slice(2)}` : year}</span>
            <button className="icon" aria-label="Next year" disabled={shiftMonth(start, 12) > today} onClick={() => setStart(shiftMonth(start, 12))}><ChevronRight size={20} /></button>
          </div></div></div>
      <dl className="stats three">
        <div><dt>Income</dt><dd>{money(data.income)}</dd>{full && <small>{change(data.income, data.previous_income)}</small>}</div>
        <div><dt>Expenses</dt><dd>{money(data.expense)}</dd>{full && <small>{change(data.expense, data.previous_expense)}</small>}</div>
        <div><dt>{kept < 0 ? "Overspent" : "Kept"}</dt><dd>{money(Math.abs(kept))}</dd></div>
      </dl>
      <TrendChart trend={data.months} />
      {!data.expense ? <p className="empty">No spending recorded in this year.</p> : <div className="split">
        <section><h2>Categories</h2>{data.categories.map((c) => (
          <div className="where" key={c.category}><p><span>{c.category}</span><span>{money(c.total)}</span></p><Meter percent={Math.round((c.total / most) * 100)} /></div>))}</section>
        <section><h2>Where you spent the most</h2><ul className="list">{data.payees.map((p) => (
          <li className="row" key={p.name}><span className="grow"><b>{p.name}</b><small>{p.count} {p.count === 1 ? "payment" : "payments"}</small></span><span className="amount">{money(p.total)}</span></li>))}</ul></section>
      </div>}
    </>
  );
}
