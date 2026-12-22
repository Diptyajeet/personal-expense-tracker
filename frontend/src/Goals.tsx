import { Plus } from "lucide-react";
import { useState } from "react";
import { api, isoDate, money, useApi, useApp, type Goal } from "./api";
import { Dialog, Form, Meter } from "./ui";

export function Goals() {
  const { refresh, toast } = useApp();
  const goals = useApi<Goal[]>("/goals");
  const [open, setOpen] = useState<"new" | { goal: Goal; action: "add" | "withdraw" | "delete" }>();
  const close = () => setOpen(undefined);
  const done = (message: string) => { toast(message); refresh(); close(); };
  if (!goals) return null;
  return (
    <>
      <div className="title"><h1>Goals</h1><button className="primary" onClick={() => setOpen("new")}><Plus size={16} aria-hidden />New goal</button></div>
      <p className="muted">Track what you set aside. Savings here do not count as expenses.</p>
      {!goals.length && <p className="empty">No goals yet. Start with something small, such as an emergency fund.</p>}
      <div className="goals">{goals.map((g) => (
        <article key={g.id}>
          <div className="title"><h2>{g.name}</h2><span className="muted">{g.percent}%</span></div>
          <p className="goal-figure">{money(g.saved)} <span className="muted">of {money(g.target_paise)}</span></p>
          <Meter percent={g.percent} />
          <p className="muted">{!g.remaining ? "Goal reached." : g.overdue ? `The target date has passed. ${money(g.remaining)} to go.`
            : g.monthly_needed ? `Save ${money(Math.ceil(g.monthly_needed / 100) * 100)} a month to get there by ${new Date(`${g.target_date}T00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" })}.`
            : `${money(g.remaining)} to go.`}</p>
          <div className="actions">
            <button onClick={() => setOpen({ goal: g, action: "add" })}>Add money</button>
            {g.saved > 0 && <button className="link" onClick={() => setOpen({ goal: g, action: "withdraw" })}>Take out</button>}
            <button className="link" onClick={() => setOpen({ goal: g, action: "delete" })}>Delete</button>
          </div>
        </article>))}</div>

      {open === "new" && <Dialog title="New goal" onClose={close}>
        <Form action="Create goal" onSubmit={async (v) => { await api("POST", "/goals", { ...v, target_date: v.target_date || null }); done("Goal created."); }}>
          <label>Name<input name="name" required maxLength={60} autoFocus autoComplete="off" /></label>
          <div className="pair"><label>Target (₹)<input name="target" inputMode="decimal" required autoComplete="off" /></label>
            <label>Target date (optional)<input name="target_date" type="date" min={isoDate(new Date(Date.now() + 864e5))} /></label></div>
        </Form></Dialog>}
      {open && open !== "new" && (open.action === "delete"
        ? <Dialog title={`Delete ${open.goal.name}?`} onClose={close}>
          <Form action="Delete goal" extra={<button type="button" onClick={close}>Cancel</button>}
            onSubmit={async () => { await api("DELETE", `/goals/${open.goal.id}`); done("Goal deleted."); }}>
            <p>This removes the goal and its savings history. It cannot be undone.</p></Form></Dialog>
        : <Dialog title={open.action === "add" ? `Add to ${open.goal.name}` : `Take out of ${open.goal.name}`} onClose={close}>
          <Form action={open.action === "add" ? "Add money" : "Take out"} onSubmit={async (v) => {
            await api("POST", `/goals/${open.goal.id}/money`, { amount: v.amount, withdraw: open.action === "withdraw" });
            done(open.action === "add" ? "Money added." : "Money taken out.");
          }}><label>Amount (₹)<input name="amount" inputMode="decimal" required autoFocus autoComplete="off" /></label></Form></Dialog>)}
    </>
  );
}
