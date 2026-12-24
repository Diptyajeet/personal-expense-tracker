import { Download, Plus, Search, Tags, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { dayName, money, useApi, useApp, type Transaction } from "./api";
import { ImportDialog } from "./Import";
import { RulesDialog } from "./Rules";
import { MonthPicker, TransactionDialog, TransactionRow } from "./ui";

type Found = { count: number; income: number; expense: number; items: Transaction[] };

export function Transactions({ month, setMonth }: { month: string; setMonth: (m: string) => void }) {
  const { categories } = useApp();
  const [all, setAll] = useState(false);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");   // "", a type, or "type:category"
  const [limit, setLimit] = useState(50);
  const [open, setOpen] = useState<Transaction | "new">();
  const [file, setFile] = useState<File>();
  const [rules, setRules] = useState(false);
  const picker = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 200);
    return () => clearTimeout(timer);
  }, [text]);
  useEffect(() => setLimit(50), [query, filter, all, month]);

  const [type, category = ""] = filter.split(":");
  const params = new URLSearchParams({ q: query, type, category, limit: String(limit) });
  if (!all) params.set("month", month);
  const found = useApi<Found>(`/transactions?${params}`);
  const days = Object.entries(Object.groupBy(found?.items ?? [], (t) => t.date));

  return (
    <>
      <div className="title"><h1>Transactions</h1>
        <div className="actions">
          <input ref={picker} type="file" accept=".pdf,.csv,application/pdf,text/csv" hidden onChange={(e) => { setFile(e.target.files?.[0]); e.target.value = ""; }} />
          <button onClick={() => picker.current!.click()}><Upload size={16} aria-hidden />Import statement</button>
          <a className="button" href={`/api/export${all ? "" : `?month=${month}`}`}><Download size={16} aria-hidden />Export</a>
          <button onClick={() => setRules(true)}><Tags size={16} aria-hidden />Rules</button>
          <button className="primary" onClick={() => setOpen("new")}><Plus size={16} aria-hidden />Add</button>
        </div></div>
      <div className="filters">
        <label className="search"><Search size={18} aria-hidden /><input type="search" aria-label="Search transactions" placeholder="Search notes and categories" value={text} onChange={(e) => setText(e.target.value)} /></label>
        <select aria-label="Filter" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">Everything</option>
          {(["expense", "income"] as const).map((kind) => (
            <optgroup key={kind} label={kind === "expense" ? "Expenses" : "Income"}>
              <option value={kind}>All {kind === "expense" ? "expenses" : "income"}</option>
              {categories[kind].map((c) => <option key={c} value={`${kind}:${c}`}>{c}</option>)}
            </optgroup>))}
          <option value="refund">Refunds</option><option value="transfer">Transfers</option>
        </select>
        <select aria-label="Period" value={all ? "all" : "month"} onChange={(e) => setAll(e.target.value === "all")}>
          <option value="month">One month</option><option value="all">All time</option>
        </select>
      </div>
      <div className="title">{all ? <span>All time</span> : <MonthPicker month={month} onChange={setMonth} />}
        {found && <span className="muted">{found.count} {found.count === 1 ? "entry" : "entries"}, {money(found.income)} earned, {money(found.expense)} spent</span>}</div>
      {found && !found.count && <p className="empty">{query || filter ? "Nothing matches. Try a different search or All time." : "No transactions in this month yet."}</p>}
      {days.map(([date, items]) => (
        <section className="day" key={date}><h2>{dayName(date)}</h2>
          <ul className="list">{items!.map((t) => <TransactionRow key={t.id} item={t} onOpen={() => setOpen(t)} />)}</ul></section>))}
      {found && found.count > found.items.length && limit < 200 && <button onClick={() => setLimit(Math.min(200, limit + 50))}>Show more</button>}
      {found && found.count > found.items.length && limit >= 200 && <p className="muted">Showing the newest 200. Search or pick a month to narrow it down.</p>}
      {open && <TransactionDialog item={open === "new" ? undefined : open} onClose={() => setOpen(undefined)} />}
      {file && <ImportDialog file={file} onClose={() => setFile(undefined)} />}
      {rules && <RulesDialog onClose={() => setRules(false)} />}
    </>
  );
}

