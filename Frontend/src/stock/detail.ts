import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { marketState } from "@/lib/clock";
import { useQuote } from "@/lib/market-socket";
import { useQuery, type Query } from "@/lib/query";
import { useStore } from "@/lib/store";
import type { StockDetail } from "@/lib/types";

interface Range { key: string; high: number; low: number }

/** 시가·고가·저가, 상하한가, 시가총액, 회사 정보. 고가와 저가는 다시 읽기 전에도 실시간 가격에 따라 넓힌다. */
export function useStockDetail(code: string): Query<StockDetail> {
  const query = useQuery<StockDetail>(`/api/stocks/${code}`, () => api.get<StockDetail>(`/api/stocks/${code}`), { every: 20_000, fresh: 2_000 });
  const price = useQuote(code)?.price ?? null;
  const key = `${code} ${useStore(marketState)?.day}`;
  const [seen, setSeen] = useState<Range | null>(null);
  useEffect(() => {
    if (price === null) return;
    setSeen((now) => {
      if (now?.key !== key) return { key, high: price, low: price };
      return price > now.high || price < now.low ? { key, high: Math.max(now.high, price), low: Math.min(now.low, price) } : now;
    });
  }, [key, price]);
  const { data } = query;
  const widened = useMemo(() => {
    if (!data || seen?.key !== key) return data;
    return { ...data, high: Math.max(data.high ?? seen.high, seen.high), low: Math.min(data.low ?? seen.low, seen.low) };
  }, [data, seen, key]);
  return { ...query, data: widened };
}
