import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { api, dayName, money, rupees, useApi, useApp, thisMonth, whole, type Alert, type Overview as Data, type Transaction } from "./api";
import { PaceChart, TrendChart } from "./charts";
import { QuickAdd } from "./QuickAdd";
import { Amount, Dialog, Form, Meter, MonthPicker, TransactionDialog, TransactionRow } from "./ui";

const ICONS = { over: CircleAlert, warning: TriangleAlert, info: Info, ok: CircleCheck };
const LEVELS = { over: "Over budget", warning: "Warning", info: "Note", ok: "On track" };

function Advice({ alerts }: { alerts: Alert[] }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <ul className="advice">
        {(all ? alerts : alerts.slice(0, 3)).map((a) => {
          const Icon = ICONS[a.level];
          return <li key={a.title} className={a.level}><Icon size={20} aria-label={LEVELS[a.level]} />
            <div><b>{a.title}</b><small>{a.detail}</small></div></li>;
        })}
      </ul>
      {alerts.length > 3 && <button className="link" onClick={() => setAll(!all)}>{all ? "Show less" : `Show ${alerts.length - 3} more`}</button>}
    </>
  );
}

export function Overview({ month, setMonth }: { month: string; setMonth: (m: string) => void }) {
  const data = useApi<Data>(`/overview?month=${month}`);
  const [open, setOpen] = useState<Transaction | "new">();
  return (
    <>
      <QuickAdd onManual={() => setOpen("new")} />
      {data && <Report data={data} month={month} setMonth={setMonth} onOpen={setOpen} />}
      {open && <TransactionDialog item={open === "new" ? undefined : open} onClose={() => setOpen(undefined)} />}
    </>
  );
}

function Report({ data, month, setMonth, onOpen }: {
  data: Data; month: string; setMonth: (m: string) => void; onOpen: (t: Transaction) => void;
}) {
  const { totals, advisor, account } = data;
  const [balance, setBalance] = useState(false);
  const planned = advisor.set_aside.reduce((sum, s) => sum + s.amount_paise, 0);
  const { overall } = advisor;
  const over = overall.remaining < 0;
  const notes = [];
  if (overall.limit) notes.push(`${money(overall.spent)} spent of ${money(overall.limit)}.`);
  if (advisor.safe_daily) notes.push(`${whole(advisor.safe_daily)} a day keeps you on budget.`);
  if (advisor.projected !== null) notes.push(`Heading for ${whole(advisor.projected)} by month end.`);
  const rate = totals.income ? Math.round((totals.balance / totals.income) * 100) : null;
  const current = month >= thisMonth();
  return (
    <>
      <section className="lead">
        <div className="lead-top"><h1>{!overall.limit ? "Spent" : over ? "Over budget by" : "Left to spend"}</h1><MonthPicker month={month} onChange={setMonth} /></div>
        <p className="figure">{money(overall.limit ? Math.abs(overall.remaining) : overall.spent)}</p>
        <p className="muted">{overall.limit ? notes.join(" ") : <>No overall budget yet. <a href="#/budgets">Set one</a> to see what is left.</>}</p>
        {planned > 0 && <p className="muted">Includes {money(planned)} set aside for {advisor.set_aside.map((s) => s.name).join(" and ")}. <a href="#/plans">See plans</a></p>}
        <PaceChart month={totals.month} daily={data.daily} previous={data.previous_daily} budget={overall.limit} />
        <dl className="stats">
          <div><dt>Income</dt><dd>{money(totals.income)}</dd></div>
          <div><dt>Expenses</dt><dd>{money(totals.expense)}</dd></div>
          <div><dt>{totals.balance < 0 ? "Overspent" : "Kept"}</dt><dd>{money(Math.abs(totals.balance))}</dd>{rate !== null && rate >= 0 && <small>{rate}% of income</small>}</div>
          <div><dt>In the bank</dt><dd>{account ? money(account.balance) : "Not set"}</dd>
            {account && account.lowest < account.balance && <small>Lowest {money(account.lowest)}, {dayName(account.lowest_date)}</small>}
            {current && <button className="link" onClick={() => setBalance(true)}>{account ? "Update" : "Set your balance"}</button>}</div>
        </dl>
      </section>
      <div className="split">
        <section><h2>Budget Advisor</h2><Advice key={month} alerts={advisor.alerts} /></section>
        <section>
          <h2>Coming up</h2>
          {data.upcoming.length ? <ul className="list">{data.upcoming.map((u) => (
            <li className="row" key={`${u.id}-${u.date}`}><span className="grow"><b>{u.note || u.category}</b><small>{dayName(u.date)}</small></span>
              <Amount type={u.type} paise={u.amount_paise} /></li>))}</ul>
            : <p className="muted">Nothing due in the next month. <a href="#/recurring">Add rent, salary or a subscription</a>.</p>}
        </section>
        <section>
          <h2>Where it went</h2>
          {!advisor.categories.some((c) => c.spent) && <p className="muted">No spending in this month yet.</p>}
          {advisor.categories.filter((c) => c.spent).slice(0, 6).map((c) => (
            <div className="where" key={c.category}><p><span>{c.category}</span><span>{money(c.spent)}</span></p>
              <Meter percent={Math.round((c.spent / advisor.categories[0].spent) * 100)} /></div>))}
        </section>
        <section>
          <h2>Recent</h2>
          {data.recent.length ? <ul className="list">{data.recent.map((t) => <TransactionRow key={t.id} item={t} showDay onOpen={() => onOpen(t)} />)}</ul>
            : <p className="muted">No transactions in this month yet.</p>}
        </section>
      </div>
      <section><div className="title"><h2>Last six months</h2><a className="muted" href="#/reports">Full year</a></div><TrendChart trend={data.trend} /></section>
      {balance && <BalanceDialog account={account} onClose={() => setBalance(false)} />}
    </>
  );
}

function BalanceDialog({ account, onClose }: { account: Data["account"]; onClose: () => void }) {
  const { refresh, toast } = useApp();
  return (
    <Dialog title="Bank balance" onClose={onClose}>
      <Form action="Save" onSubmit={async (values) => {
        await api("PUT", "/balance", values);
        toast("Balance saved.");
        refresh();
        onClose();
      }}>
        <label>What your bank shows now (₹)<input name="amount" inputMode="decimal" required autoComplete="off" defaultValue={account ? rupees(account.balance) : ""} /></label>
        <label>Warn me below (₹)<input name="low" inputMode="decimal" required autoComplete="off" defaultValue={account ? rupees(account.low) : "1000"} /></label>
        <p className="muted">Every entry you add from now on updates it. Importing a statement checks it against the bank.</p>
      </Form>
    </Dialog>
  );
}
