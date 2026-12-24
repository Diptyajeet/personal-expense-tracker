import { Pause, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, dayName, isoDate, rupees, useApi, useApp, type Recurring as Rule } from "./api";
import { Amount, Dialog, Form, TransactionFields } from "./ui";

export function Recurring() {
  const { refresh, toast } = useApp();
  const rules = useApi<Rule[]>("/recurring");
  const [adding, setAdding] = useState(false);
  if (!rules) return null;

  async function run(work: Promise<unknown>, message: string, undo?: () => Promise<unknown>) {
    try { await work; toast(message, undo); refresh(); } catch (e) { toast((e as Error).message); }
  }
  return (
    <>
      <div className="title"><h1>Recurring</h1><button className="primary" onClick={() => setAdding(true)}><Plus size={16} aria-hidden />Add recurring</button></div>
      <p className="muted">These are recorded for you on their date, and counted in the Budget Advisor forecast.</p>
      {!rules.length && <p className="empty">Nothing here yet. Add your rent, salary or subscriptions once and stop typing them in.</p>}
      <ul className="list">{rules.map((r) => {
        const name = r.note || r.category;
        const restore = () => api("POST", "/recurring", { ...r, amount: rupees(r.amount_paise), date: r.next_date });
        return (
          <li className={r.active ? "row" : "row paused"} key={r.id}>
            <span className="grow"><b>{name}</b><small>{r.frequency[0].toUpperCase() + r.frequency.slice(1)} · {r.active ? `Next ${dayName(r.next_date)}` : "Paused"}</small></span>
            <Amount type={r.type} paise={r.amount_paise} />
            <button className="icon" aria-label={`${r.active ? "Pause" : "Resume"} ${name}`} title={r.active ? "Pause" : "Resume"}
              onClick={() => run(api("PATCH", `/recurring/${r.id}`, { active: !r.active }), `${name} ${r.active ? "paused" : "resumed"}.`)}>
              {r.active ? <Pause size={18} /> : <Play size={18} />}</button>
            <button className="icon" aria-label={`Delete ${name}`} title="Delete"
              onClick={() => run(api("DELETE", `/recurring/${r.id}`), `${name} will no longer repeat.`, r.active ? restore : undefined)}><Trash2 size={18} /></button>
          </li>);
      })}</ul>
      {adding && <Dialog title="Add recurring" onClose={() => setAdding(false)}>
        <Form action="Add recurring" onSubmit={async (v) => {
          await api("POST", "/recurring", v);
          toast(v.date <= isoDate() ? "Added, and past dates were recorded." : "Added.");
          refresh();
          setAdding(false);
        }}>
          <TransactionFields simple />
          <label>Repeats<select name="frequency" defaultValue="monthly"><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="yearly">Yearly</option></select></label>
          <p className="muted">The date is the first payment. Past dates are recorded straight away.</p>
        </Form></Dialog>}
    </>
  );
}
