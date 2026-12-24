import { useEffect, useState } from "react";
import { api, dayName, isIn, money, useApp, type Categories, type Kind } from "./api";
import { Dialog, Form } from "./ui";

type Row = { row: number; status: "new" | "duplicate" | "error"; message?: string; type: Kind; amount: string; category: string; note: string; person: string; date: string };
type Found = { rows: Row[]; statement?: { start: string; end: string; opening: number; closing: number; count: number } };

const paise = (row: Row) => Math.round(Number(row.amount) * 100);
const same = (a: Row, b: Row) => a.note === b.note && isIn(a.type) === isIn(b.type);

function toBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve((reader.result as string).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("The file could not be opened."));
    reader.readAsDataURL(file);
  });
}

/** Reads a CSV or an SBI statement PDF, shows what it found, and saves only the new rows. */
export function ImportDialog({ file, onClose }: { file: File; onClose: () => void }) {
  const { categories, demo, refresh, toast } = useApp();
  const pdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  const [found, setFound] = useState<Found>();
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState("");
  const [changed, setChanged] = useState<Record<string, Row>>({});

  async function read(password = "") {
    if (demo && pdf) throw new Error("PDF import is turned off in the live demo, so nobody uploads a real bank statement. It works when you run the app on your own computer.");
    if (file.size > 8 * 1024 * 1024) throw new Error("That file is too large. The limit is 8 MB.");
    setFound(pdf ? await api<Found>("POST", "/import/pdf", { file: await toBase64(file), password })
      : { rows: await api<Row[]>("POST", "/import/preview", { text: await file.text() }) });
  }
  useEffect(() => {
    read().catch((e: Error) => (pdf && e.message.includes("locked") ? setLocked(true) : setError(e.message)));
  }, []);

  function move(row: Row, value: string) {
    const [type, category] = value.split(":") as [Kind, string];
    const update = (r: Row) => ({ ...r, type, category, person: category === "Friends" ? r.note : "" });
    setFound({ ...found!, rows: found!.rows.map((r) => (r.status === "new" && same(r, row) ? update(r) : r)) });
    setChanged({ ...changed, [`${isIn(row.type)}:${row.note}`]: update(row) });
  }
  async function save(values: Record<string, string>) {
    const { added } = await api<{ added: number }>("POST", "/import", { rows: found!.rows, statement: found!.statement });
    if (values.remember) {
      for (const row of Object.values(changed)) {
        if (row.type !== "refund" && row.note.length <= 60) await api("POST", "/rules", { text: row.note, type: row.type, category: row.category }).catch(() => {});
      }
    }
    toast(`${added} ${added === 1 ? "transaction" : "transactions"} imported.`);
    refresh();
    onClose();
  }
  if (!found) return (
    <Dialog key={locked ? "locked" : "reading"} title="Import statement" onClose={onClose}>
      {error ? <><p className="error" role="alert">{error}</p><div className="actions spaced"><button onClick={onClose}>Close</button></div></>
        : locked ? <Form action="Open" onSubmit={(v) => read(v.password)}>
          <p>{file.name} is locked.</p>
          <label>PDF password<input name="password" type="password" required autoComplete="off" /></label>
          <p className="muted">It is used once, on this computer, and never saved.</p></Form>
        : <p className="muted">Reading {file.name}…</p>}
    </Dialog>
  );
  const count = (status: Row["status"]) => found.rows.filter((r) => r.status === status).length;
  const fresh = count("new"), problems = count("error"), info = found.statement;
  return (
    <Dialog key="preview" title="Import statement" wide onClose={onClose}>
      {info && <p>{dayName(info.start)} to {dayName(info.end)}. All {info.count} rows match the bank’s totals, ending at {money(info.closing)}.</p>}
      <p className="muted">{fresh} new, {count("duplicate")} already saved{problems > 0 && `, ${problems} with problems`}. Only new rows are added. Changing a category changes every row with the same name.</p>
      <Form action={fresh ? `Import ${fresh}` : info ? "Update bank balance" : "Nothing to import"} disabled={!fresh && !info} extra={<button type="button" onClick={onClose}>Cancel</button>} onSubmit={save}>
        <ul className="list preview">{found.rows.filter((r) => r.status !== "duplicate").map((r) => (
          <li className="row" key={r.row}>{r.status === "error" ? <span className="grow"><b>Row {r.row}</b><small>{r.message}</small></span> : <>
            <span className="grow"><b>{r.note || r.category}</b><small>{dayName(r.date)}</small></span>
            <CategorySelect row={r} categories={categories} onChange={(value) => move(r, value)} />
            <span className={`amount ${r.type}`}>{isIn(r.type) ? "+" : "−"}{money(paise(r))}</span></>}</li>))}</ul>
        {Object.keys(changed).length > 0 && <label className="check"><input type="checkbox" name="remember" defaultChecked />Remember my category changes for next time</label>}
      </Form>
    </Dialog>
  );
}

function CategorySelect({ row, categories, onChange }: { row: Row; categories: Categories; onChange: (value: string) => void }) {
  const groups: [Kind, string][] = isIn(row.type) ? [["income", "Income"], ["refund", "Refund"], ["transfer_in", "Transfer"]] : [["expense", "Expense"], ["transfer_out", "Transfer"]];
  return (
    <select className="small" aria-label={`Category for ${row.note}`} value={`${row.type}:${row.category}`} onChange={(e) => onChange(e.target.value)}>
      {groups.map(([kind, label]) => <optgroup key={kind} label={label}>{categories[kind].map((c) => <option key={c} value={`${kind}:${c}`}>{c}</option>)}</optgroup>)}
    </select>
  );
}
