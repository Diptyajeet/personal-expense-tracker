import { CalendarClock, ChartColumn, House, List, Moon, Sun, Target, Users } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, AppContext, thisMonth, type Categories } from "./api";
import { Budgets } from "./Budgets";
import { Friends } from "./Friends";
import { Goals } from "./Goals";
import { Overview } from "./Overview";
import { Plans } from "./Plans";
import { Recurring } from "./Recurring";
import { Reports } from "./Reports";
import { Transactions } from "./Transactions";

const PAGES = [
  ["", "Overview", House], ["transactions", "Transactions", List], ["budgets", "Budgets", Target],
  ["plans", "Plans", CalendarClock], ["friends", "Friends", Users], ["reports", "Reports", ChartColumn],
] as const;
/** Three pages that look ahead share one place in the menu. */
const AHEAD = [["plans", "Big payments"], ["recurring", "Recurring"], ["goals", "Goals"]] as const;
const currentPage = () => location.hash.replace(/^#\/?/, "");

export function App() {
  const [page, setPage] = useState(currentPage);
  const [month, setMonth] = useState(thisMonth);
  const [version, setVersion] = useState(0);
  const [categories, setCategories] = useState<Categories>();
  const [demo, setDemo] = useState(false);
  const [message, setMessage] = useState<{ text: string; undo?: () => Promise<unknown> } | null>(null);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme!);
  const timer = useRef(0);

  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const toast = useCallback((text: string, undo?: () => Promise<unknown>) => {
    setMessage({ text, undo });
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMessage(null), undo ? 8000 : 4000);
  }, []);
  const context = useMemo(() => ({ version, refresh, toast, demo, categories: categories! }), [version, demo, categories]);

  useEffect(() => {
    const onHash = () => { setPage(currentPage()); scrollTo(0, 0); };
    addEventListener("hashchange", onHash);
    api<Categories>("GET", "/categories").then(setCategories, (e) => toast(e.message));
    api<{ public: boolean }>("GET", "/info").then((info) => setDemo(info.public), () => {});
    // The server announces every change, including ones made in the console app.
    const events = new EventSource("/api/events");
    events.onmessage = refresh;
    return () => { removeEventListener("hashchange", onHash); events.close(); };
  }, []);

  function switchTheme() {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    setTheme(next);
  }
  async function undo() {
    const work = message!.undo!;
    setMessage(null);
    try { await work(); refresh(); } catch (e) { toast((e as Error).message); }
  }
  const ahead = AHEAD.some(([id]) => id === page);
  return (
    <AppContext value={context}>
      <header className="top">
        <a className="name" href="#/">Expense Tracker</a>
        <nav aria-label="Main">{PAGES.map(([id, label, Icon]) => (
          <a key={id} href={`#/${id}`} aria-current={page === id || (id === "plans" && ahead) ? "page" : undefined}><Icon size={20} aria-hidden /><span>{label}</span></a>))}</nav>
        <button className="icon" onClick={switchTheme} aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"}>{theme === "dark" ? <Sun size={20} /> : <Moon size={20} />}</button>
      </header>
      <main>{demo && <p className="notice">Live demo with sample data. Only you see your changes, and they are cleared regularly. Please don’t enter real bank details.</p>}
        {ahead && <nav className="tabs" aria-label="Plans">{AHEAD.map(([id, label]) => (
          <a key={id} href={`#/${id}`} aria-current={page === id ? "page" : undefined}>{label}</a>))}</nav>}
        {categories && (
        page === "transactions" ? <Transactions month={month} setMonth={setMonth} />
        : page === "budgets" ? <Budgets month={month} setMonth={setMonth} />
        : page === "plans" ? <Plans />
        : page === "friends" ? <Friends />
        : page === "reports" ? <Reports />
        : page === "goals" ? <Goals />
        : page === "recurring" ? <Recurring />
        : <Overview month={month} setMonth={setMonth} />)}</main>
      <div className="toast-area" role="status">{message && <div className="toast"><span>{message.text}</span>{message.undo && <button className="link" onClick={undo}>Undo</button>}</div>}</div>
    </AppContext>
  );
}
