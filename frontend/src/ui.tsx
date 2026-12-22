import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, dayName, isoDate, money, monthName, rupees, shiftMonth, useApp } from "./api";
import type { Draft, Kind, Line, Transaction } from "./api";

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current!.showModal();  // focuses the close button, so move on to the first field
    ref.current!.querySelector<HTMLInputElement>("input:not([type=radio])")?.focus();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onClose={onClose}>
      <header>
        <h2>{title}</h2>
        <button className="icon" aria-label="Close" onClick={() => ref.current!.close()}><X size={20} /></button>
      </header>
      {children}
    </dialog>
  );
}

/** A form that shows server errors in place and blocks double submits. */
export function Form({ onSubmit, action, extra, children }: {
  onSubmit: (values: Record<string, string>) => Promise<unknown>; action: string; extra?: ReactNode; children: ReactNode;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    setError("");
    setBusy(true);
    try { await onSubmit(values); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  return (
    <form className="form" onSubmit={submit}>
      {children}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions"><button className="primary" disabled={busy}>{action}</button>{extra}</div>
    </form>
  );
}

export function TransactionFields({ value }: { value?: Partial<Draft> }) {
  const { categories } = useApp();
  const [type, setType] = useState<Kind>(value?.type ?? "expense");
  return (
    <>
      <div className="segmented" role="radiogroup" aria-label="Type">
        {(["expense", "income"] as const).map((kind) => (
          <label key={kind}>
            <input type="radio" name="type" value={kind} checked={type === kind} onChange={() => setType(kind)} />
            <span>{kind === "expense" ? "Expense" : "Income"}</span>
          </label>
        ))}
      </div>
      <label>Amount (₹)<input name="amount" inputMode="decimal" autoComplete="off" required autoFocus defaultValue={value?.amount} /></label>
      <label>Note<input name="note" maxLength={200} autoComplete="off" defaultValue={value?.note} /></label>
      <div className="pair">
        <label>Category
          <select key={type} name="category" defaultValue={value?.category}>
            {categories[type].map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label>Date<input name="date" type="date" required defaultValue={value?.date ?? isoDate()} /></label>
      </div>
    </>
  );
}

export function TransactionDialog({ item, onClose }: { item?: Transaction; onClose: () => void }) {
  const { refresh, toast } = useApp();
  const draft = item && { ...item, amount: rupees(item.amount_paise) };
  async function remove() {
    try {
      await api("DELETE", `/transactions/${item!.id}`);
      toast("Transaction deleted.", () => api("POST", "/transactions", draft));
      refresh();
      onClose();
    } catch (e) { toast((e as Error).message); }
  }
  return (
    <Dialog title={item ? "Edit transaction" : "Add transaction"} onClose={onClose}>
      <Form action={item ? "Save changes" : "Add"}
        extra={item && <button type="button" className="danger" onClick={remove}>Delete</button>}
        onSubmit={async (values) => {
          await (item ? api("PUT", `/transactions/${item.id}`, values) : api("POST", "/transactions", values));
          toast(item ? "Changes saved." : "Transaction added.");
          refresh();
          onClose();
        }}>
        <TransactionFields value={draft} />
      </Form>
    </Dialog>
  );
}

export function TransactionRow({ item, onOpen, showDay }: { item: Transaction; onOpen: () => void; showDay?: boolean }) {
  return (
    <li>
      <button className="row" onClick={onOpen}>
        <span className="grow"><b>{item.note || item.category}</b>
          <small>{[item.note && item.category, showDay && dayName(item.date), item.recurring_id && "Recurring"].filter(Boolean).join(" · ")}</small></span>
        <Amount type={item.type} paise={item.amount_paise} />
      </button>
    </li>
  );
}

export const Amount = ({ type, paise }: { type: Kind; paise: number }) =>
  <span className={`amount ${type}`}>{type === "income" ? "+" : "−"}{money(paise)}</span>;

export function MonthPicker({ month, onChange }: { month: string; onChange: (month: string) => void }) {
  return (
    <div className="month">
      <button className="icon" aria-label="Previous month" onClick={() => onChange(shiftMonth(month, -1))}><ChevronLeft size={20} /></button>
      <span aria-live="polite">{monthName(month)}</span>
      <button className="icon" aria-label="Next month" onClick={() => onChange(shiftMonth(month, 1))}><ChevronRight size={20} /></button>
    </div>
  );
}

export function Meter({ percent, status = "ok", mark }: { percent: number; status?: Line["status"]; mark?: number | null }) {
  return (
    <div className={`meter ${status}`} role="img" aria-label={`${percent}%`}>
      <i style={{ width: `${Math.min(percent, 100)}%` }} />
      {mark != null && <b style={{ left: `min(${mark}%, calc(100% - 2px))` }} />}
    </div>
  );
}
