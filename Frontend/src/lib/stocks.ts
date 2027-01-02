import { useEffect, useMemo } from "react";
import { api } from "./api";
import { marketState } from "./clock";
import { useQuote } from "./market-socket";
import { createStore, readSaved, useSelect, writeSaved } from "./store";
import type { Stock } from "./types";

// 종목의 이름과 마지막으로 읽은 시세. 여러 화면이 같은 종목을 물으면 한 번에 모아 묻는다.

const known = createStore<ReadonlyMap<string, Stock | null>>(
  new Map(readSaved<[string, Stock][]>("stocks", [])),
);
const wanted = new Set<string>();
const asked = new Set<string>();
let timer: ReturnType<typeof setTimeout> | null = null;

export function rememberStocks(stocks: Stock[]): void {
  if (stocks.length === 0) return;
  known.set((now) => {
    const next = new Map(now);
    for (const stock of stocks) {
      next.delete(stock.code);
      next.set(stock.code, pick(stock));
    }
    return next;
  });
  const saved = [...known.get()].filter((entry): entry is [string, Stock] => entry[1] !== null).slice(-200);
  writeSaved("stocks", saved);
}

function pick(stock: Stock): Stock {
  const { code, name, market, price, prev_close, change_pct, volume, value, t } = stock;
  return { code, name, market, price, prev_close, change_pct, volume, value, t };
}

// 날이 바뀌면 전일 종가가 달라진다. 물어본 적이 있는 종목을 다시 읽는다.
let day: string | undefined;
marketState.subscribe(() => {
  const now = marketState.get()?.day;
  if (!now || now === day) return;
  if (day) {
    const again = [...asked];
    asked.clear();
    ask(again);
  }
  day = now;
});

function ask(codes: string[]): void {
  for (const code of codes) if (code && !asked.has(code)) wanted.add(code);
  if (wanted.size === 0 || timer) return;
  timer = setTimeout(async () => {
    timer = null;
    const batch = [...wanted].slice(0, 200);
    for (const code of batch) {
      wanted.delete(code);
      asked.add(code);
    }
    try {
      const answer = await api.get<{ stocks: Stock[] }>("/api/stocks", { codes: batch.join(",") });
      rememberStocks(answer.stocks);
      const missing = batch.filter((code) => !answer.stocks.some((stock) => stock.code === code));
      if (missing.length) known.set((now) => new Map([...now, ...missing.map((code) => [code, null] as const)]));
    } catch {
      for (const code of batch) asked.delete(code); // 다음에 다시 묻는다
    }
    if (wanted.size) ask([]);
  }, 15);
}

/** 종목 하나. 아직 모르면 undefined, 없는 종목이면 null. */
export function useStock(code: string | null | undefined): Stock | null | undefined {
  useEffect(() => {
    if (code) ask([code]);
  }, [code]);
  return useSelect(known, useMemo(() => (map: ReadonlyMap<string, Stock | null>) => (code ? map.get(code) : undefined), [code]));
}

export function useStocks(codes: string[]): Map<string, Stock | null> {
  const key = codes.join(",");
  useEffect(() => {
    if (key) ask(key.split(","));
  }, [key]);
  const map = useSelect(known, identity);
  return useMemo(() => {
    const picked = new Map<string, Stock | null>();
    for (const code of key ? key.split(",") : []) {
      const stock = map.get(code);
      if (stock !== undefined) picked.set(code, stock);
    }
    return picked;
  }, [key, map]);
}

const identity = (map: ReadonlyMap<string, Stock | null>) => map;

export function stockOf(code: string): Stock | null | undefined {
  return known.get().get(code);
}

/** 종목을 이름의 가나다순으로 세운다. 이름을 모르는 종목은 코드로 견준다. */
export const byName = (codes: readonly string[]): string[] => [...codes].sort((a, b) => nameOf(a).localeCompare(nameOf(b), "ko"));

export function nameOf(code: string): string {
  if (code === "KOSPI") return "코스피";
  if (code === "KOSDAQ") return "코스닥";
  return known.get().get(code)?.name ?? code;
}

/** 이름을 읽어 둔다. 코드 편집기가 기준 종목의 이름을 보여 줄 때 쓴다. */
export async function loadStocks(codes: string[]): Promise<void> {
  const missing = codes.filter((code) => known.get().get(code) === undefined);
  if (missing.length === 0) return;
  const answer = await api.get<{ stocks: Stock[] }>("/api/stocks", { codes: missing.join(",") });
  rememberStocks(answer.stocks);
}

export const marketLabel = (market: string | null | undefined): string => (market === "KOSDAQ" ? "코스닥" : market === "KOSPI" ? "코스피" : "");

/** 이름과 실시간 현재가를 함께 준다. 화면에 보이지 않는 줄은 `visible`을 false로 둔다. */
export function useLiveStock(code: string | null | undefined, visible = true): Stock | null | undefined {
  const stock = useStock(code);
  const quote = useQuote(code ?? null, visible);
  return useMemo(() => {
    if (!stock || !quote) return stock;
    const price = quote.price ?? stock.price;
    const counted = price !== null && stock.prev_close ? Math.round(((price - stock.prev_close) / stock.prev_close) * 10_000) / 100 : stock.change_pct;
    return {
      ...stock,
      price,
      change_pct: quote.change_pct ?? counted,
      volume: quote.volume ?? stock.volume,
      value: quote.value ?? stock.value,
      t: quote.t ?? stock.t,
    };
  }, [stock, quote]);
}
