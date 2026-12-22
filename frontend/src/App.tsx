import { House, List, Moon, PiggyBank, Repeat, Sun, Target } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, AppContext, thisMonth, type Categories } from "./api";
import { Budgets } from "./Budgets";
import { Goals } from "./Goals";
import { Overview } from "./Overview";
import { Recurring } from "./Recurring";
import { Transactions } from "./Transactions";

const PAGES = [
  ["", "Overview", House], ["transactions", "Transactions", List], ["budgets", "Budgets", Target],
  ["goals", "Goals", PiggyBank], ["recurring", "Recurring", Repeat],
] as const;
const currentPage = () => location.hash.replace(/^#\/?/, "");

export function App() {
  const [page, setPage] = useState(currentPage);
  const [month, setMonth] = useState(thisMonth);
  const [version, setVersion] = useState(0);
  const [categories, setCategories] = useState<Categories>();
  const [message, setMessage] = useState<{ text: string; undo?: () => Promise<unknown> } | null>(null);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme!);
  const timer = useRef(0);

  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const toast = useCallback((text: string, undo?: () => Promise<unknown>) => {
    setMessage({ text, undo });
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMessage(null), undo ? 8000 : 4000);
  }, []);
  const context = useMemo(() => ({ version, refresh, toast, categories: categories! }), [version, categories]);

  useEffect(() => {
    const onHash = () => { setPage(currentPage()); scrollTo(0, 0); };
    addEventListener("hashchange", onHash);
    api<Categories>("GET", "/categories").then(setCategories, (e) => toast(e.message));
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
  return (
    <AppContext value={context}>
      <header className="top">
        <a className="name" href="#/">Expense Tracker</a>
        <nav aria-label="Main">{PAGES.map(([id, label, Icon]) => (
          <a key={id} href={`#/${id}`} aria-current={page === id ? "page" : undefined}><Icon size={20} aria-hidden /><span>{label}</span></a>))}</nav>
        <button className="icon" onClick={switchTheme} aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"}>{theme === "dark" ? <Sun size={20} /> : <Moon size={20} />}</button>
      </header>
      <main>{categories && (
        page === "transactions" ? <Transactions month={month} setMonth={setMonth} />
        : page === "budgets" ? <Budgets month={month} setMonth={setMonth} />
        : page === "goals" ? <Goals />
        : page === "recurring" ? <Recurring />
        : <Overview month={month} setMonth={setMonth} />)}</main>
      <div className="toast-area" role="status">{message && <div className="toast"><span>{message.text}</span>{message.undo && <button className="link" onClick={undo}>Undo</button>}</div>}</div>
    </AppContext>
  );
}
