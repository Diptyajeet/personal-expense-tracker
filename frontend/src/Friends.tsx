import { Plus } from "lucide-react";
import { useState } from "react";
import { api, dayName, isoDate, money, rupees, useApi, useApp, type Transaction } from "./api";
import { Dialog, Form, TransactionDialog, TransactionRow } from "./ui";

type Friend = { name: string; balance: number; last: string; count: number };
type Data = { friends: Friend[]; suggested: { name: string; sent: number; received: number; count: number }[] };
const ACTIONS = { split: "I paid, split it", owed: "They paid for me", received: "They paid me back", paid: "I paid them back" };
type Action = keyof typeof ACTIONS;
type Preset = { person?: string; action?: Action; amount?: string };

export function Friends() {
  const { refresh, toast } = useApp();
  const data = useApi<Data>("/friends");
  const [adding, setAdding] = useState<Preset>();
  const [open, setOpen] = useState<string>();
  if (!data) return null;
  const owed = data.friends.reduce((sum, f) => sum + Math.max(f.balance, 0), 0);
  const owe = data.friends.reduce((sum, f) => sum + Math.max(-f.balance, 0), 0);
  const friend = data.friends.find((f) => f.name === open);

  async function track(name: string) {
    try {
      const { changed } = await api<{ changed: number }>("POST", "/friends/track", { name });
      toast(`${changed} payments with ${name} are now tracked here.`, () => api("POST", "/friends/untrack", { name }));
      refresh();
    } catch (e) { toast((e as Error).message); }
  }
  return (
    <>
      <div className="title"><h1>Friends</h1><button className="primary" onClick={() => setAdding({})}><Plus size={16} aria-hidden />Add shared cost</button></div>
      {data.friends.length > 0
        ? <dl className="stats two"><div><dt>You are owed</dt><dd>{money(owed)}</dd></div><div><dt>You owe</dt><dd>{money(owe)}</dd></div></dl>
        : <p className="empty">Split a bill and the app keeps count. Only your own share counts as spending.</p>}
      <ul className="list">{data.friends.map((f) => (
        <li key={f.name}><button className="row" onClick={() => setOpen(f.name)}>
          <span className="grow"><b>{f.name}</b><small>Last payment {dayName(f.last)}</small></span>
          <span className="amount">{f.balance ? <>{f.balance > 0 ? "Owes you " : "You owe "}{money(Math.abs(f.balance))}</> : <span className="muted">Settled</span>}</span>
        </button></li>))}</ul>
      {data.suggested.length > 0 && <section>
        <h2>Are these friends?</h2>
        <p className="muted">You have both paid and been paid by them. Tracking takes these payments out of your income and spending, and works out who owes whom.</p>
        <ul className="list">{data.suggested.map((s) => (
          <li className="row" key={s.name}><span className="grow"><b>{s.name}</b><small>You sent {money(s.sent)}, they sent {money(s.received)}</small></span>
            <button onClick={() => track(s.name)}>Track</button></li>))}</ul>
      </section>}
      {friend && !adding && <FriendDialog friend={friend} onClose={() => setOpen(undefined)}
        onAdd={(preset) => { setOpen(undefined); setAdding(preset); }} />}
      {adding && <SharedDialog preset={adding} names={data.friends.map((f) => f.name)} onClose={() => setAdding(undefined)} />}
    </>
  );
}

function FriendDialog({ friend, onClose, onAdd }: { friend: Friend; onClose: () => void; onAdd: (p: Preset) => void }) {
  const { refresh, toast } = useApp();
  const found = useApi<{ items: Transaction[] }>(`/transactions?category=Friends&limit=200&q=${encodeURIComponent(friend.name)}`);
  const [editing, setEditing] = useState<Transaction>();
  const items = found?.items.filter((t) => t.person === friend.name) ?? [];
  async function change(action: "settle" | "untrack", message: string) {
    try {
      await api("POST", `/friends/${action}`, { name: friend.name });
      toast(message);
      refresh();
      onClose();
    } catch (e) { toast((e as Error).message); }
  }
  if (editing) return <TransactionDialog item={editing} onClose={() => setEditing(undefined)} />;
  return (
    <Dialog title={friend.name} onClose={onClose}>
      <p className="goal-figure">{!friend.balance ? "Settled" : friend.balance > 0 ? `Owes you ${money(friend.balance)}` : `You owe ${money(-friend.balance)}`}</p>
      <div className="actions spaced">
        <button className="primary" onClick={() => onAdd({ person: friend.name, action: friend.balance < 0 ? "paid" : friend.balance > 0 ? "received" : "split", amount: friend.balance ? rupees(Math.abs(friend.balance)) : undefined })}>{friend.balance ? "Record payment" : "Add shared cost"}</button>
        {friend.balance !== 0 && <button onClick={() => change("settle", `${friend.name} is settled.`)}>Mark as settled</button>}
      </div>
      {friend.balance !== 0 && <p className="muted">Mark as settled if you squared up in cash, or if these payments were not loans.</p>}
      <ul className="list preview">{items.map((t) => <TransactionRow key={t.id} item={t} showDay onOpen={() => setEditing(t)} />)}</ul>
      {items.some((t) => !t.split_id && t.note.toLowerCase() === friend.name.toLowerCase()) && <button className="link" onClick={() => change("untrack", `${friend.name} is no longer tracked.`)}>Stop tracking</button>}
    </Dialog>
  );
}

function SharedDialog({ preset, names, onClose }: { preset: Preset; names: string[]; onClose: () => void }) {
  const { categories, refresh, toast } = useApp();
  const [action, setAction] = useState<Action>(preset.action ?? "split");
  const [amount, setAmount] = useState(preset.amount ?? "");
  const [share, setShare] = useState<string>();   // set once the user types their own figure
  const cost = action === "split" || action === "owed";
  const half = Number(amount.replace(/,/g, "")) / 2;
  return (
    <Dialog title="Add shared cost" onClose={onClose}>
      <Form action="Save" onSubmit={async (v) => {
        await api("POST", "/friends", v);
        toast("Saved.");
        refresh();
        onClose();
      }}>
        <label>What happened<select name="action" value={action} onChange={(e) => setAction(e.target.value as Action)}>
          {Object.entries(ACTIONS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
        <label>Friend<input name="person" list="friends" required maxLength={60} autoComplete="off" defaultValue={preset.person} /></label>
        <datalist id="friends">{names.map((n) => <option key={n} value={n} />)}</datalist>
        <div className="pair"><label>{action === "split" ? "Whole amount (₹)" : action === "owed" ? "Your share (₹)" : "Amount (₹)"}
          <input name="amount" inputMode="decimal" required autoComplete="off" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
          {action === "split" ? <label>Their share (₹)<input name="share" inputMode="decimal" required autoComplete="off" value={share ?? (half ? String(Math.round(half * 100) / 100) : "")} onChange={(e) => setShare(e.target.value)} /></label>
            : <label>Date<input name="date" type="date" required defaultValue={isoDate()} /></label>}</div>
        {cost && <div className="pair"><label>Category<select name="category">{categories.expense.map((c) => <option key={c}>{c}</option>)}</select></label>
          {action === "split" && <label>Date<input name="date" type="date" required defaultValue={isoDate()} /></label>}</div>}
        <label>Note<input name="note" maxLength={200} autoComplete="off" /></label>
        {cost && <p className="muted">{action === "split" ? "Your part counts as spending. Their part does not." : "Counts as spending, but your bank balance stays the same until you pay them back."}</p>}
      </Form>
    </Dialog>
  );
}
