import { createContext, useContext, useEffect, useState } from "react";

export type Kind = "income" | "expense" | "refund" | "transfer_out" | "transfer_in";
export const isIn = (kind: Kind) => kind === "income" || kind === "refund" || kind === "transfer_in";
export type Transaction = {
  id: number; type: Kind; amount_paise: number; category: string; note: string; date: string;
  recurring_id: number | null; person: string; split_id: number | null;
};
export type Draft = { type: Kind; amount: string; category: string; note: string; date: string; person?: string };
export type Line = {
  category: string; spent: number; limit: number; remaining: number; percent: number | null;
  status: "none" | "ok" | "warning" | "over";
};
export type Alert = { level: "over" | "warning" | "info" | "ok"; title: string; detail: string };
export type Totals = { month: string; income: number; expense: number; balance: number };
export type Upcoming = Pick<Transaction, "id" | "type" | "amount_paise" | "category" | "note" | "date">;
export type Overview = {
  totals: Totals; previous: Totals; trend: Totals[]; daily: number[]; previous_daily: number[];
  recent: Transaction[]; upcoming: Upcoming[];
  advisor: {
    overall: Line; categories: Line[]; alerts: Alert[]; projected: number | null;
    safe_daily: number | null; month_progress: number | null; set_aside: Share[];
  };
  account: { balance: number; date: string; lowest: number; lowest_date: string; low: number } | null;
};
export type Share = { name: string; category: string; amount_paise: number };
export type Plan = {
  id: number; name: string; category: string; every_months: number; amount_paise: number; due_date: string;
  start_month: string; paid: boolean; monthly: number; overdue: boolean; set_aside: number; matches: Transaction[];
};
export type CategoryRule = { id: number; text: string; flow: "in" | "out"; type: Kind; category: string; rename: string };
export type Recurring = Transaction & { frequency: string; next_date: string; active: number };
export type Goal = {
  id: number; name: string; target_paise: number; target_date: string | null; saved: number;
  remaining: number; percent: number; monthly_needed: number | null; overdue: boolean;
};
export type Categories = Record<Kind, string[]>;

export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Can't reach the server. Check your connection, or that server.py is still running.");
  }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new Error(data.error ?? "Something went wrong on the server.");
  return data;
}

/** What every page needs: the category names, a refresh signal and a way to show a message. */
export const AppContext = createContext<{
  version: number; demo: boolean;
  refresh: () => void;
  toast: (message: string, undo?: () => Promise<unknown>) => void;
  categories: Categories;
}>(null!);
export const useApp = () => useContext(AppContext);

/** Loads a path and reloads it whenever data changes, keeping the old data on screen meanwhile. */
export function useApi<T>(path: string) {
  const { version, toast } = useApp();
  const [data, setData] = useState<T>();
  useEffect(() => {
    let current = true;
    api<T>("GET", path).then(
      (result) => current && setData(result),
      (error) => current && toast(error.message),
    );
    return () => { current = false; };
  }, [path, version]);
  return data;
}

// ---------- formatting ----------
export function money(paise: number) {
  const digits = paise % 100 ? 2 : 0;
  return new Intl.NumberFormat("en-IN", {
    style: "currency", currency: "INR", minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(paise / 100);
}
export const whole = (paise: number) => money(Math.floor(paise / 100) * 100);
export const compact = (paise: number) =>
  new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(paise / 100);
export const rupees = (paise: number) => (paise / 100).toFixed(paise % 100 ? 2 : 0);

export function isoDate(d = new Date()) {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
export const thisMonth = () => isoDate().slice(0, 7);
export function shiftMonth(month: string, by: number) {
  const [y, m] = month.split("-").map(Number);
  return isoDate(new Date(y, m - 1 + by, 1)).slice(0, 7);
}
export function monthName(month: string, short = false) {
  const [y, m] = month.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-IN", short ? { month: "short" } : { month: "long", year: "numeric" });
}
export function dayName(date: string) {
  const day = new Date(`${date}T00:00`);
  const gap = Math.round((day.getTime() - new Date(`${isoDate()}T00:00`).getTime()) / 864e5);
  if (gap >= -1 && gap <= 1) return ["Yesterday", "Today", "Tomorrow"][gap + 1];
  const sameYear = day.getFullYear() === new Date().getFullYear();
  return day.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: sameYear ? undefined : "numeric" });
}
