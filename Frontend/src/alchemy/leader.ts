import { api } from "@/lib/api";
import { rememberStocks } from "@/lib/stocks";
import type { Stock } from "@/lib/types";
import { STOCK_CODE } from "./words";

// 기준 종목을 이름으로 적으면 종목 코드로 바꾼다(FE-STRAT-20).

export type LeaderMatch =
  | { kind: "one"; stock: Stock }
  | { kind: "many"; stocks: Stock[] }
  | { kind: "none" };

const CHOICES = 6;

/** 적은 글에 맞는 종목을 고른다. 이름이 똑같은 것이 하나면 그것이다. */
export function matchLeader(text: string, found: Stock[]): LeaderMatch {
  const wanted = text.trim().toLowerCase();
  const same = found.filter((stock) => stock.name.toLowerCase() === wanted || stock.code.toLowerCase() === wanted);
  if (same.length === 1) return { kind: "one", stock: same[0] };
  const candidates = same.length > 1 ? same : found;
  if (candidates.length === 0) return { kind: "none" };
  if (candidates.length === 1) return { kind: "one", stock: candidates[0] };
  return { kind: "many", stocks: candidates.slice(0, CHOICES) };
}

export async function searchLeader(text: string, limit = 20): Promise<Stock[]> {
  const answer = await api.get<{ stocks: Stock[] }>("/api/stocks/search", { q: text.trim(), limit });
  rememberStocks(answer.stocks);
  return answer.stocks;
}

/** 종목 코드 모양의 글이 정말 있는 종목인지. 읽지 못하면 null. */
export async function leaderExists(code: string): Promise<boolean | null> {
  if (!STOCK_CODE.test(code)) return false;
  try {
    const answer = await api.get<{ stocks: Stock[] }>("/api/stocks", { codes: code });
    rememberStocks(answer.stocks);
    return answer.stocks.length > 0;
  } catch {
    return null;
  }
}
