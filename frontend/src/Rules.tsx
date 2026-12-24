import { Trash2 } from "lucide-react";
import { api, useApi, useApp, type CategoryRule, type Kind } from "./api";
import { Dialog, Form } from "./ui";

const GROUPS: [Kind, string][] = [["expense", "Money out: expense"], ["transfer_out", "Money out: transfer"], ["income", "Money in: income"], ["refund", "Money in: refund"], ["transfer_in", "Money in: transfer"]];

export function RulesDialog({ onClose }: { onClose: () => void }) {
  const { categories, refresh, toast } = useApp();
  const rules = useApi<CategoryRule[]>("/rules");
  async function remove(rule: CategoryRule) {
    try { await api("DELETE", `/rules/${rule.id}`); toast("Rule deleted. Entries it filed stay as they are."); refresh(); } catch (e) { toast((e as Error).message); }
  }
  return (
    <Dialog title="Category rules" onClose={onClose}>
      <Form key={rules?.length} action="Add rule" onSubmit={async (v) => {
        const [type, category] = v.target.split(":");
        const { changed } = await api<{ changed: number }>("POST", "/rules", { text: v.text, type, category, rename: v.rename });
        toast(`Rule saved. ${changed} ${changed === 1 ? "entry" : "entries"} updated.`);
        refresh();
      }}>
        <p className="muted">When a name contains this text, file it here. This applies to old entries, quick add and imports.</p>
        <label>Name contains<input name="text" required minLength={3} maxLength={60} autoComplete="off" /></label>
        <div className="pair"><label>File under<select name="target">{GROUPS.map(([kind, label]) => (
          <optgroup key={kind} label={label}>{categories[kind].map((c) => <option key={c} value={`${kind}:${c}`}>{c}</option>)}</optgroup>))}</select></label>
          <label>Show as (optional)<input name="rename" maxLength={60} autoComplete="off" /></label></div>
      </Form>
      {rules && rules.length > 0 && <ul className="list preview">{rules.map((r) => (
        <li className="row" key={r.id}><span className="grow"><b>{r.text}</b><small>{r.flow === "in" ? "Money in" : "Money out"} · {r.category}{r.rename && ` · Shown as ${r.rename}`}</small></span>
          <button className="icon" aria-label={`Delete rule for ${r.text}`} title="Delete" onClick={() => remove(r)}><Trash2 size={18} /></button></li>))}</ul>}
    </Dialog>
  );
}
