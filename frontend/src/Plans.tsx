import { Plus } from "lucide-react";
import { useState } from "react";
import { api, dayName, isoDate, money, monthName, rupees, thisMonth, useApi, useApp, type Plan } from "./api";
import { Dialog, Form, Meter } from "./ui";

type Suggestion = Pick<Plan, "name" | "category" | "every_months" | "amount_paise" | "due_date"> & { count: number };
type Data = { plans: Plan[]; suggested: Suggestion[] };
const REPEAT: Record<number, string> = { 0: "Once", 3: "Every 3 months", 6: "Every 6 months", 12: "Every year" };

export function Plans() {
  const { refresh, toast } = useApp();
  const data = useApi<Data>("/plans");
  const [open, setOpen] = useState<"new" | Suggestion | { plan: Plan; action: "pay" | "delete" }>();
  const close = () => setOpen(undefined);
  const done = (message: string) => { toast(message); refresh(); close(); };
  if (!data) return null;
  return (
    <>
      <div className="title"><h1>Big payments</h1><button className="primary" onClick={() => setOpen("new")}><Plus size={16} aria-hidden />Plan a payment</button></div>
      <p className="muted">Budgets count a monthly share of each payment, so one large bill does not break a single month.</p>
      {data.suggested.map((s) => (
        <p className="notice" key={s.name}><span><b>{s.name}</b> has come up {s.count} times, about {REPEAT[s.every_months].toLowerCase()}. The next one may be {money(s.amount_paise)} around {dayName(s.due_date)}.</span>
          <button onClick={() => setOpen(s)}>Plan for it</button></p>))}
      {!data.plans.length && !data.suggested.length && <p className="empty">No payments planned. Add college fees, insurance or anything else that costs a lot at once.</p>}
      <div className="goals">{data.plans.map((p) => (
        <article key={p.id}>
          <div className="title"><h2>{p.name}</h2><span className="muted">{p.paid ? "Paid" : REPEAT[p.every_months]}</span></div>
          <p className="goal-figure">{money(p.amount_paise)} <span className="muted">{p.paid ? `paid ${dayName(p.due_date)}` : `due ${dayName(p.due_date)}`}</span></p>
          {!p.paid && <>
            <Meter percent={Math.round((p.set_aside / p.amount_paise) * 100)} status={p.overdue ? "over" : "ok"} />
            <p className="muted">{p.overdue ? "The due date has passed. Mark it as paid, or delete it." : thisMonth() < p.start_month ? `Starts in ${monthName(p.start_month)}, at ${money(p.monthly)} a month.`
              : `${money(p.set_aside)} counted so far, at ${money(p.monthly)} a month.`}</p></>}
          <div className="actions">
            {!p.paid && <button onClick={() => setOpen({ plan: p, action: "pay" })}>Mark as paid</button>}
            <button className="link" onClick={() => setOpen({ plan: p, action: "delete" })}>Delete</button>
          </div>
        </article>))}</div>

      {open && (open === "new" || "count" in open) && <PlanDialog from={open === "new" ? undefined : open} onClose={close} onDone={done} />}
      {open && open !== "new" && "plan" in open && (open.action === "delete"
        ? <Dialog title={`Delete ${open.plan.name}?`} onClose={close}>
          <Form action="Delete plan" extra={<button type="button" onClick={close}>Cancel</button>}
            onSubmit={async () => { await api("DELETE", `/plans/${open.plan.id}`); done("Plan deleted."); }}>
            <p>Payments you already made are kept, and count in full in the month you paid them.</p></Form></Dialog>
        : <PayDialog plan={open.plan} onClose={close} onDone={done} />)}
    </>
  );
}

function PlanDialog({ from, onClose, onDone }: { from?: Suggestion; onClose: () => void; onDone: (m: string) => void }) {
  const { categories } = useApp();
  return (
    <Dialog title="Plan a payment" onClose={onClose}>
      <Form action="Save plan" onSubmit={async (v) => { await api("POST", "/plans", { ...v, every_months: Number(v.every_months) }); onDone("Payment planned."); }}>
        <label>Name<input name="name" required maxLength={60} autoComplete="off" defaultValue={from?.name} /></label>
        <div className="pair"><label>Amount (₹)<input name="amount" inputMode="decimal" required autoComplete="off" defaultValue={from && rupees(from.amount_paise)} /></label>
          <label>Category<select name="category" defaultValue={from?.category ?? "Education"}>{categories.expense.map((c) => <option key={c}>{c}</option>)}</select></label></div>
        <div className="pair"><label>Due date<input name="due_date" type="date" required min={isoDate()} defaultValue={from?.due_date} /></label>
          <label>Repeats<select name="every_months" defaultValue={from?.every_months ?? 0}>{[0, 3, 6, 12].map((n) => <option key={n} value={n}>{REPEAT[n]}</option>)}</select></label></div>
        <label>Spread from<input name="start_month" type="month" required defaultValue={thisMonth()} /></label>
        <p className="muted">Pick an earlier month if you have already been saving for it.</p>
      </Form>
    </Dialog>
  );
}

function PayDialog({ plan, onClose, onDone }: { plan: Plan; onClose: () => void; onDone: (m: string) => void }) {
  const [choice, setChoice] = useState(plan.matches.length ? String(plan.matches[0].id) : "new");
  return (
    <Dialog title={`${plan.name} paid`} onClose={onClose}>
      <Form action="Mark as paid" onSubmit={async (v) => {
        await api("POST", `/plans/${plan.id}/paid`, choice === "new" ? { amount: v.amount, date: v.date } : { transaction_id: Number(choice) });
        onDone(plan.every_months ? "Marked as paid. The next one is planned." : "Marked as paid.");
      }}>
        {plan.matches.length > 0 && <label>Payment<select value={choice} onChange={(e) => setChoice(e.target.value)}>
          {plan.matches.map((t) => <option key={t.id} value={t.id}>{t.note || t.category}, {money(t.amount_paise)}, {dayName(t.date)}</option>)}
          <option value="new">Record a new payment</option></select></label>}
        {choice === "new" && <div className="pair"><label>Amount (₹)<input name="amount" inputMode="decimal" required autoComplete="off" defaultValue={rupees(plan.amount_paise)} /></label>
          <label>Date<input name="date" type="date" required defaultValue={isoDate()} /></label></div>}
      </Form>
    </Dialog>
  );
}
