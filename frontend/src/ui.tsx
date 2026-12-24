import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, dayName, isIn, isoDate, money, monthName, rupees, shiftMonth, useApp } from "./api";
import type { Draft, Kind, Line, Transaction } from "./api";

export function Dialog({ title, wide, onClose, children }: { title: string; wide?: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current!.showModal();  // focuses the close button, so move on to the first field
    ref.current!.querySelector<HTMLInputElement>("input:not([type=radio]):not([type=hidden])")?.focus();
  }, []);
  return (
    <dialog ref={ref} className={wide ? "wide" : undefined} aria-label={title} onClose={onClose}>
      <header>
        <h2>{title}</h2>
        <button className="icon" aria-label="Close" onClick={() => ref.current!.close()}><X size={20} /></button>
      </header>
      {children}
    </dialog>
  );
}

/** A form that shows server errors in place and blocks double submits. */
export function Form({ onSubmit, action, extra, disabled, children }: {
  onSubmit: (values: Record<string, string>) => Promise<unknown>; action: string; extra?: ReactNode; disabled?: boolean; children: ReactNode;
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
      <div className="actions"><button className="primary" disabled={busy || disabled}>{action}</button>{extra}</div>
    </form>
  );
}

const LABELS: Record<Kind, string> = {
  expense: "Expense", income: "Income", refund: "Refund", transfer_out: "Money out", transfer_in: "Money in",
};
const HINTS: Partial<Record<Kind, string>> = {
  refund: "Takes money off your spending in this category.",
  transfer_out: "Your own money moving, such as an investment. It does not count as spending.",
  transfer_in: "Your own money coming back. It does not count as income.",
};

/** `simple` offers only income and expense, for payments that repeat. */
export function TransactionFields({ value, simple }: { value?: Partial<Draft>; simple?: boolean }) {
  const { categories } = useApp();
  const [type, setType] = useState<Kind>(value?.type ?? "expense");
  const [category, setCategory] = useState(value?.category ?? categories[value?.type ?? "expense"][0]);
  const moving = type.startsWith("transfer");
  function choose(kind: Kind) {
    setType(kind);
    if (!categories[kind].includes(category)) setCategory(categories[kind][0]);
  }
  return (
    <>
      <div className="segmented" role="radiogroup" aria-label="Type">
        {(["expense", "income", ...(simple ? [] : ["refund", "transfer_out"])] as Kind[]).map((kind) => (
          <label key={kind}>
            <input type="radio" name="kind" checked={kind === "transfer_out" ? moving : type === kind} onChange={() => choose(kind)} />
            <span>{kind === "transfer_out" ? "Transfer" : LABELS[kind]}</span>
          </label>
        ))}
      </div>
      <input type="hidden" name="type" value={type} />
      {HINTS[type] && <p className="muted">{HINTS[type]}</p>}
      {moving && <label>Direction<select value={type} onChange={(e) => choose(e.target.value as Kind)}>
        <option value="transfer_out">Money out</option><option value="transfer_in">Money in</option></select></label>}
      <label>Amount (₹)<input name="amount" inputMode="decimal" autoComplete="off" required autoFocus defaultValue={value?.amount} /></label>
      <label>Note<input name="note" maxLength={200} autoComplete="off" defaultValue={value?.note} /></label>
      <div className="pair">
        <label>Category
          <select name="category" value={category} onChange={(e) => setCategory(e.target.value)}>
            {categories[type].map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label>Date<input name="date" type="date" required defaultValue={value?.date ?? isoDate()} /></label>
      </div>
      {category === "Friends" && <label>Friend<input name="person" required maxLength={60} autoComplete="off" defaultValue={value?.person} /></label>}
    </>
  );
}

export function TransactionDialog({ item, onClose }: { item?: Transaction; onClose: () => void }) {
  const { refresh, toast } = useApp();
  const [splitting, setSplitting] = useState(false);
  const draft = item && { ...item, amount: rupees(item.amount_paise) };
  async function remove() {
    try {
      await api("DELETE", `/transactions/${item!.id}`);
      if (item!.split_id) toast("All parts of this split were deleted.");
      else toast("Transaction deleted.", () => api("POST", "/transactions", draft));
      refresh();
      onClose();
    } catch (e) { toast((e as Error).message); }
  }
  if (splitting) return (
    <Dialog key="split" title={`Split ${money(item!.amount_paise)}`} onClose={onClose}>
      <Form action="Split" onSubmit={async (values) => {
        await api("POST", `/transactions/${item!.id}/split`, values);
        toast(`${values.person} owes you ${money(Math.round(Number(values.share.replace(/,/g, "")) * 100))} for this.`);
        refresh();
        onClose();
      }}>
        <p className="muted">Only your own share will count as spending.</p>
        <label>Friend<input name="person" required maxLength={60} autoComplete="off" /></label>
        <label>Their share (₹)<input name="share" inputMode="decimal" required autoComplete="off" defaultValue={rupees(Math.round(item!.amount_paise / 2))} /></label>
      </Form>
    </Dialog>
  );
  return (
    <Dialog title={item ? "Edit transaction" : "Add transaction"} onClose={onClose}>
      <Form action={item ? "Save changes" : "Add"}
        extra={item && <>
          {item.type === "expense" && <button type="button" onClick={() => setSplitting(true)}>Split with a friend</button>}
          <button type="button" className="danger" onClick={remove}>Delete</button></>}
        onSubmit={async (values) => {
          await (item ? api("PUT", `/transactions/${item.id}`, values) : api("POST", "/transactions", values));
          let message = item ? "Changes saved." : "Transaction added.";
          if (values.always) {
            const { changed } = await api<{ changed: number }>("POST", "/rules", { text: item!.note, type: values.type, category: values.category });
            message = `Saved, and ${changed} other ${changed === 1 ? "entry was" : "entries were"} updated.`;
          }
          toast(message);
          refresh();
          onClose();
        }}>
        <TransactionFields value={draft} />
        {item && !item.split_id && item.type !== "refund" && item.note.replace(/\s/g, "").length > 2 && item.note.length <= 60 &&
          <label className="check"><input type="checkbox" name="always" />Always file “{item.note}” like this, including old entries</label>}
      </Form>
    </Dialog>
  );
}

export function TransactionRow({ item, onOpen, showDay }: { item: Transaction; onOpen: () => void; showDay?: boolean }) {
  return (
    <li>
      <button className="row" onClick={onOpen}>
        <span className="grow"><b>{item.note || item.category}</b>
          <small>{[item.note && item.category, item.type === "refund" && "Refund", item.person !== item.note && item.person, showDay && dayName(item.date), item.recurring_id && "Recurring"].filter(Boolean).join(" · ")}</small></span>
        <Amount type={item.type} paise={item.amount_paise} />
      </button>
    </li>
  );
}

export const Amount = ({ type, paise }: { type: Kind; paise: number }) =>
  <span className={`amount ${type}`}>{isIn(type) ? "+" : "−"}{money(paise)}</span>;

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
