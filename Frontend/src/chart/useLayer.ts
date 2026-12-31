import { useMemo } from "react";
import { api } from "@/lib/api";
import { useQuery } from "@/lib/query";
import type { StrategyOrder } from "@/lib/types";
import { useUser } from "@/lib/user";
import { useChartStrategy } from "@/strategy/live";
import { useCheck } from "@/strategy/useCheck";
import type { StrategyLayer } from "./MarketChart";

const PAGE = 1000;

/** 켜 둔 매매 전략이 이 종목에 낸 주문을 모두 읽는다. 앞의 것이 빠지면 체결이 있던 봉을 없던 것으로 그린다. */
export async function readAllOrders(code: string): Promise<StrategyOrder[]> {
  const orders: StrategyOrder[] = [];
  for (;;) {
    const page = await api.get<{ orders: StrategyOrder[]; more: boolean }>("/api/live/orders", { code, limit: PAGE, before: orders.at(-1)?.id });
    orders.push(...page.orders);
    if (!page.more || page.orders.length === 0) return orders;
  }
}

/** 켜 둔 차트 전략을 이 종목의 차트에 그릴 것으로 바꾼다. 매매 기록을 읽는 코드면 기록도 받는다(FE-RUN-03, FE-RUN-05). */
export function useChartLayer(code: string): StrategyLayer | null {
  const strategy = useChartStrategy();
  const user = useUser();
  const check = useCheck(strategy?.source ?? null);
  const wantsFills = check?.ok === true && check.requirements.fills;
  const orders = useQuery<StrategyOrder[]>(wantsFills && user ? `/api/live/orders?code=${code}#all` : null, () => readAllOrders(code), { fresh: 10_000 });
  return useMemo(() => {
    if (!strategy) return null;
    return { name: strategy.name, source: strategy.source, orders: wantsFills ? orders.data ?? null : undefined };
  }, [strategy, wantsFills, orders.data]);
}
