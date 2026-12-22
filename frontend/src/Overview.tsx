import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { dayName, money, useApi, whole, type Alert, type Overview as Data, type Transaction } from "./api";
import { PaceChart, TrendChart } from "./charts";
import { QuickAdd } from "./QuickAdd";
import { Amount, Meter, MonthPicker, TransactionDialog, TransactionRow } from "./ui";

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
  const { totals, advisor } = data;
  const { overall } = advisor;
  const over = overall.remaining < 0;
  const notes = [];
  if (overall.limit) notes.push(`${money(overall.spent)} spent of ${money(overall.limit)}.`);
  if (advisor.safe_daily) notes.push(`${whole(advisor.safe_daily)} a day keeps you on budget.`);
  if (advisor.projected !== null) notes.push(`Heading for ${whole(advisor.projected)} by month end.`);
  const rate = totals.income ? Math.round((totals.balance / totals.income) * 100) : null;
  return (
    <>
      <section className="lead">
        <div className="lead-top"><h1>{!overall.limit ? "Spent" : over ? "Over budget by" : "Left to spend"}</h1><MonthPicker month={month} onChange={setMonth} /></div>
        <p className="figure">{money(overall.limit ? Math.abs(overall.remaining) : totals.expense)}</p>
        <p className="muted">{overall.limit ? notes.join(" ") : <>No overall budget yet. <a href="#/budgets">Set one</a> to see what is left.</>}</p>
        <PaceChart month={totals.month} daily={data.daily} previous={data.previous_daily} budget={overall.limit} />
        <dl className="stats">
          <div><dt>Income</dt><dd>{money(totals.income)}</dd></div>
          <div><dt>Expenses</dt><dd>{money(totals.expense)}</dd></div>
          <div><dt>Balance</dt><dd>{money(totals.balance)}</dd></div>
          <div><dt>Income kept</dt><dd>{rate === null ? "No income yet" : `${rate}%`}</dd></div>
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
      <section><h2>Last six months</h2><TrendChart trend={data.trend} /></section>
    </>
  );
}
