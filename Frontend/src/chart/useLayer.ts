import { useMemo } from "react";
import { api } from "@/lib/api";
import { useQuery } from "@/lib/query";
import type { StrategyOrder } from "@/lib/types";
import { useUser } from "@/lib/user";
import { useChartStrategies } from "@/strategy/live";
import { useCheck } from "@/strategy/useCheck";
import type { StrategyLayer } from "./MarketChart";
import { CHART_STRATEGY_LIMIT } from "./settings";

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

const SLOTS = Array.from({ length: CHART_STRATEGY_LIMIT }, (_, index) => index);

/** 켜 둔 차트 전략들을 이 종목의 차트에 그릴 것으로 바꾼다. 매매 기록을 읽는 코드가 있으면 기록도 받는다(FE-RUN-03, FE-RUN-05). */
export function useChartLayers(code: string): StrategyLayer[] {
  const strategies = useChartStrategies();
  const user = useUser();
  // 훅의 수가 바뀌지 않게 자리 수만큼 늘 검사한다.
  const wants = SLOTS.map((index) => {
    const check = useCheck(strategies[index]?.source ?? null);
    return check?.ok === true && check.requirements.fills;
  });
  const wantsFills = wants.some(Boolean);
  const orders = useQuery<StrategyOrder[]>(wantsFills && user ? `/api/live/orders?code=${code}#all` : null, () => readAllOrders(code), { fresh: 10_000 });
  const key = wants.join();
  return useMemo(
    () => strategies.slice(0, CHART_STRATEGY_LIMIT).map((strategy, index) => ({ name: strategy.name, source: strategy.source, orders: wants[index] ? orders.data ?? null : undefined })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [strategies, key, orders.data],
  );
}
