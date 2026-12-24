import { useState } from "react";
import { api, money, monthName, rupees, useApi, useApp, type Line, type Share } from "./api";
import { Meter, MonthPicker } from "./ui";

type Data = { overall: Line; categories: Line[]; suggested: Record<string, number>; month_progress: number | null; set_aside: Share[] };

export function Budgets({ month, setMonth }: { month: string; setMonth: (m: string) => void }) {
  const { refresh, toast } = useApp();
  const data = useApi<Data>(`/budgets?month=${month}`);
  if (!data) return null;

  async function save(limits: Record<string, string>, message: string) {
    try {
      await api("PUT", "/budgets", { month, limits });
      toast(message);
      refresh();
      return true;
    } catch (e) { toast((e as Error).message); return false; }
  }
  const lines = [data.overall, ...data.categories];
  const missing = lines.filter((l) => !l.limit && data.suggested[l.category]);
  return (
    <>
      <div className="title"><h1>Budgets</h1><MonthPicker month={month} onChange={setMonth} /></div>
      <p className="muted">Changes apply from {monthName(month)} until you change them again.
        {data.month_progress !== null && " The mark on each bar is today."}</p>
      {data.set_aside.length > 0 && <p className="muted">{data.set_aside.map((s) => `${s.category} includes ${money(s.amount_paise)} set aside for ${s.name}.`).join(" ")} <a href="#/plans">See plans</a></p>}
      {missing.length > 0 && <p className="notice"><span>{missing.length === 1 ? "1 budget is" : `${missing.length} budgets are`} not set. Fill {missing.length === 1 ? "it" : "them"} from your last three months?</span>
        <button onClick={() => save(Object.fromEntries(missing.map((l) => [l.category, rupees(data.suggested[l.category])])), "Suggested budgets saved.")}>Use suggestions</button></p>}
      <div className="budgets">{lines.map((line) => (
        <BudgetRow key={`${month}-${line.category}-${line.limit}`} line={line} mark={data.month_progress} suggested={data.suggested[line.category]}
          onSave={(value) => save({ [line.category]: value }, value.trim() && Number(value) !== 0 ? `${line.category} budget saved.` : `${line.category} budget removed.`)} />))}</div>
    </>
  );
}

function BudgetRow({ line, mark, suggested, onSave }: {
  line: Line; mark: number | null; suggested?: number; onSave: (value: string) => Promise<boolean>;
}) {
  const initial = line.limit ? rupees(line.limit) : "";
  const [value, setValue] = useState(initial);
  const commit = async () => { if (value.trim() !== initial && !(await onSave(value))) setValue(initial); };
  return (
    <div className={line.category === "Overall" ? "budget overall" : "budget"}>
      <div className="budget-top">
        <span className="grow"><b>{line.category}</b><small>{line.limit
          ? line.remaining < 0 ? `${money(line.spent)} spent, ${money(-line.remaining)} over` : `${money(line.spent)} spent, ${money(line.remaining)} left`
          : `${money(line.spent)} spent`}</small></span>
        <label className="limit-input"><span aria-hidden>₹</span>
          <input aria-label={`${line.category} monthly budget`} inputMode="decimal" autoComplete="off" value={value}
            placeholder={suggested ? `Try ${rupees(suggested)}` : "No limit"} onChange={(e) => setValue(e.target.value)} onBlur={commit}
            onKeyDown={(e) => { if (e.key === "Enter") commit(); }} /></label>
      </div>
      {line.limit > 0 && <Meter percent={line.percent!} status={line.status} mark={mark} />}
    </div>
  );
}
