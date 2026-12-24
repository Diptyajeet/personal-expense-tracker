import { CornerDownLeft } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, dayName, isIn, money, useApp, type Draft } from "./api";

/** Type "250 lunch yesterday": the server reads it, you confirm or adjust, Enter saves. */
export function QuickAdd({ onManual }: { onManual: () => void }) {
  const { categories, refresh, toast } = useApp();
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [category, setCategory] = useState("");  // set when the user overrules the guess

  useEffect(() => {
    setError("");
    if (!text.trim()) { setDraft(null); setCategory(""); return; }
    let current = true;
    const timer = setTimeout(() => {
      api<Draft>("POST", "/parse", { text }).then((d) => current && setDraft(d), () => current && setDraft(null));
    }, 150);
    return () => { current = false; clearTimeout(timer); };
  }, [text]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      // Parse again so a fast typist never saves an outdated preview.
      const latest = await api<Draft>("POST", "/parse", { text });
      if (categories[latest.type].includes(category)) latest.category = category;
      if (latest.category === "Friends") latest.person ||= latest.note;
      await api("POST", "/transactions", latest);
      toast(`Added ${money(Math.round(Number(latest.amount) * 100))} to ${latest.category}.`);
      setText("");
      refresh();
    } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  const chosen = draft && categories[draft.type].includes(category) ? category : draft?.category;
  return (
    <form className="quick" onSubmit={submit}>
      <div className="quick-box">
        <input aria-label="Quick add" placeholder="250 lunch yesterday" value={text} autoComplete="off" maxLength={200}
          onChange={(e) => setText(e.target.value)} />
        <button className="primary" disabled={!text.trim() || busy}>Add <CornerDownLeft size={16} aria-hidden /></button>
      </div>
      <div className="quick-info" aria-live="polite">
        {error ? <span className="error">{error}</span>
          : draft ? <>
            <b>{draft.type.startsWith("transfer") ? isIn(draft.type) ? "Money in" : "Money out" : draft.type === "income" ? "Income" : "Expense"} {money(Math.round(Number(draft.amount) * 100))}</b>
            <select aria-label="Category" value={chosen} onChange={(e) => setCategory(e.target.value)}>
              {categories[draft.type].map((c) => <option key={c}>{c}</option>)}
            </select>
            <span>{dayName(draft.date)}</span>
            {draft.note && <span className="muted">{draft.note}</span>}
          </>
          : <span className="muted">{text.trim() ? "Include an amount." : "Type an amount and what it was for, or "}
            {!text.trim() && <button type="button" className="link" onClick={onManual}>fill in a form</button>}</span>}
      </div>
    </form>
  );
}
