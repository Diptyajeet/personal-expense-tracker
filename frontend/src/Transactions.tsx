import { Download, Plus, Search, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, dayName, money, useApi, useApp, type Kind, type Transaction } from "./api";
import { Dialog, MonthPicker, TransactionDialog, TransactionRow } from "./ui";

type Found = { count: number; income: number; expense: number; items: Transaction[] };
type Row = { row: number; status: "new" | "duplicate" | "error"; message?: string; type?: Kind; amount?: string; category?: string; note?: string; date?: string };

export function Transactions({ month, setMonth }: { month: string; setMonth: (m: string) => void }) {
  const { categories, toast } = useApp();
  const [all, setAll] = useState(false);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");   // "", a type, or "type:category"
  const [limit, setLimit] = useState(50);
  const [open, setOpen] = useState<Transaction | "new">();
  const [file, setFile] = useState<{ text: string; rows: Row[] }>();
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

  async function choose(chosen?: File) {
    if (!chosen) return;
    try {
      const content = await chosen.text();
      setFile({ text: content, rows: await api<Row[]>("POST", "/import/preview", { text: content }) });
    } catch (e) { toast((e as Error).message); }
    picker.current!.value = "";
  }
  return (
    <>
      <div className="title"><h1>Transactions</h1>
        <div className="actions">
          <input ref={picker} type="file" accept=".csv,text/csv" hidden onChange={(e) => choose(e.target.files?.[0])} />
          <button onClick={() => picker.current!.click()}><Upload size={16} aria-hidden />Import CSV</button>
          <a className="button" href={`/api/export${all ? "" : `?month=${month}`}`}><Download size={16} aria-hidden />Export</a>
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
        </select>
        <select aria-label="Period" value={all ? "all" : "month"} onChange={(e) => setAll(e.target.value === "all")}>
          <option value="month">One month</option><option value="all">All time</option>
        </select>
      </div>
      <div className="title">{all ? <span>All time</span> : <MonthPicker month={month} onChange={setMonth} />}
        {found && <span className="muted">{found.count} {found.count === 1 ? "entry" : "entries"}, {money(found.income)} in, {money(found.expense)} out</span>}</div>
      {found && !found.count && <p className="empty">{query || filter ? "Nothing matches. Try a different search or All time." : "No transactions in this month yet."}</p>}
      {days.map(([date, items]) => (
        <section className="day" key={date}><h2>{dayName(date)}</h2>
          <ul className="list">{items!.map((t) => <TransactionRow key={t.id} item={t} onOpen={() => setOpen(t)} />)}</ul></section>))}
      {found && found.count > found.items.length && limit < 200 && <button onClick={() => setLimit(Math.min(200, limit + 50))}>Show more</button>}
      {found && found.count > found.items.length && limit >= 200 && <p className="muted">Showing the newest 200. Search or pick a month to narrow it down.</p>}
      {open && <TransactionDialog item={open === "new" ? undefined : open} onClose={() => setOpen(undefined)} />}
      {file && <ImportDialog file={file} onClose={() => setFile(undefined)} />}
    </>
  );
}

function ImportDialog({ file, onClose }: { file: { text: string; rows: Row[] }; onClose: () => void }) {
  const { refresh, toast } = useApp();
  const [busy, setBusy] = useState(false);
  const count = (status: Row["status"]) => file.rows.filter((r) => r.status === status).length;
  const fresh = count("new");
  async function save() {
    setBusy(true);
    try {
      const { added } = await api<{ added: number }>("POST", "/import", { text: file.text });
      toast(`${added} transactions imported.`);
      refresh();
      onClose();
    } catch (e) { toast((e as Error).message); setBusy(false); }
  }
  return (
    <Dialog title="Import CSV" onClose={onClose}>
      <p>{fresh} new, {count("duplicate")} already saved, {count("error")} with problems. Only new rows are added.</p>
      <ul className="list preview">{file.rows.slice(0, 100).map((r) => (
        <li className="row" key={r.row}><span className="grow"><b>{r.status === "error" ? `Row ${r.row}` : r.note || r.category}</b>
          <small>{r.status === "error" ? r.message : `${r.date} · ${r.category}${r.status === "duplicate" ? " · Already saved" : ""}`}</small></span>
          {r.amount && <span className={`amount ${r.type}`}>{r.type === "income" ? "+" : "−"}{r.amount}</span>}</li>))}</ul>
      {file.rows.length > 100 && <p className="muted">Showing the first 100 of {file.rows.length} rows.</p>}
      <div className="actions"><button className="primary" disabled={!fresh || busy} onClick={save}>Import {fresh}</button><button onClick={onClose}>Cancel</button></div>
    </Dialog>
  );
}
