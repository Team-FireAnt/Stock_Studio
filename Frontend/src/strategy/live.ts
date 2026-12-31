import { chartStrategy, type ChartStrategy } from "@/chart/settings";
import { confirmAction } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { quoted } from "@/lib/hangul";
import { invalidate, peekQueryData, setQueryData, useQuery } from "@/lib/query";
import { useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { LiveStrategy, Strategy, User } from "@/lib/types";
import { currentUser, useUser } from "@/lib/user";
import { KEYS } from "@/lib/user-socket";

// 전략의 목록, 켜기와 끄기. 매매 전략은 서버에, 차트 전략은 이 브라우저에 켠다(FE-STRAT-11).

const NO_STRATEGIES: Strategy[] = [];

export function useStrategies() {
  const user = useUser();
  const query = useQuery<{ strategies: Strategy[] }>(user ? KEYS.strategies : null, () => api.get(KEYS.strategies), { fresh: 5_000 });
  return { strategies: query.data?.strategies ?? NO_STRATEGIES, query };
}

export function useLive(): { on: LiveStrategy | null; ended: LiveStrategy | null; known: boolean } {
  const user = useUser();
  const query = useQuery<{ strategies: LiveStrategy[] }>(user ? KEYS.live : null, () => api.get(KEYS.live), { fresh: 5_000, every: 60_000 });
  const strategies = query.data?.strategies;
  return {
    on: strategies?.find((item) => item.state === "on") ?? null,
    ended: strategies?.find((item) => item.state !== "on") ?? null,
    known: strategies !== undefined,
  };
}

const ownedBy = (user: User | null | undefined, saved: ChartStrategy | null) => (user && saved?.owner === user.id ? saved : null);

/** 로그인한 사람이 켜 둔 차트 전략. 로그아웃하면 그리지 않고, 다시 로그인하면 이어서 그린다. */
export function useChartStrategy(): ChartStrategy | null {
  const user = useUser();
  const saved = useStore(chartStrategy);
  return ownedBy(user, saved);
}

export interface RunRequest { codes: string[]; fee_pct: number; tax_pct: number }

/** 매매 전략을 서버에 켠다. 켜지 못하면 까닭을 알리고 false를 준다. */
export async function turnOnTrade(strategy: Strategy, request: RunRequest): Promise<boolean> {
  try {
    const live = await api.post<LiveStrategy>(KEYS.live, { strategy_id: strategy.id, source: strategy.source, ...request });
    setQueryData<{ strategies: LiveStrategy[] }>(KEYS.live, { strategies: [live] });
    showToast(`${quoted(strategy.name, "을", "를")} 켰어요. 창을 닫아도 서버에서 돌아요.`, "good", { to: "/my/live", label: "보기" });
    return true;
  } catch (error) {
    showToast(reasonOf(error), "bad");
    return false;
  }
}

export async function turnOffTrade(live: LiveStrategy): Promise<boolean> {
  const waiting = live.pending_orders.length;
  const yes = await confirmAction({
    title: `${quoted(live.name, "을", "를")} 끌까요?`, yes: "끄기", danger: true,
    body: waiting > 0
      ? `기다리던 주문 ${waiting}건은 체결되지 않은 것으로 남아요. 이미 산 주식은 그대로 있고, 전략이 더는 팔지 않아요.`
      : "이미 산 주식은 그대로 있고, 전략이 더는 사고팔지 않아요. 지난 기록은 내 투자에 남아요.",
  });
  if (!yes) return false;
  try {
    const ended = await api.delete<LiveStrategy>(`${KEYS.live}/${live.id}`);
    setQueryData<{ strategies: LiveStrategy[] }>(KEYS.live, { strategies: [ended] });
    invalidate((key) => key.startsWith("/api/orders") || key.startsWith("/api/live/"));
    showToast(`${quoted(live.name, "을", "를")} 껐어요.`);
    return true;
  } catch (error) {
    showToast(reasonOf(error), "bad");
    return false;
  }
}

/** 같은 종류가 이미 켜져 있으면 막고 까닭을 알린다. */
export function turnOnChart(strategy: Strategy): boolean {
  const user = currentUser.get();
  if (!user) return false;
  const on = ownedBy(user, chartStrategy.get());
  if (on && on.id !== strategy.id) {
    showToast(`차트 전략은 하나만 켤 수 있어요. 지금은 ${quoted(on.name, "이", "가")} 켜져 있어요. 먼저 꺼 주세요.`, "warn");
    return false;
  }
  chartStrategy.set({ id: strategy.id, owner: user.id, name: strategy.name, source: strategy.source, since: Date.now() / 1000 });
  showToast(`${quoted(strategy.name, "을", "를")} 차트에 그려요. 주문은 나가지 않아요.`, "good");
  return true;
}

export function turnOffChart(): void {
  chartStrategy.set(null);
}

/** 저장한 코드가 바뀌면 켜 둔 차트 전략도 새 코드로 그린다. */
export function followSavedStrategy(strategy: Strategy): void {
  const on = chartStrategy.get();
  if (on?.id === strategy.id && (on.source !== strategy.source || on.name !== strategy.name)) {
    chartStrategy.set({ ...on, source: strategy.source, name: strategy.name });
  }
}

export const isChartOn = (id: number): boolean => ownedBy(currentUser.get(), chartStrategy.get())?.id === id;
export const isTradeOn = (id: number): boolean =>
  (peekQueryData<{ strategies: LiveStrategy[] }>(KEYS.live)?.strategies ?? []).some((live) => live.state === "on" && live.request.strategy_id === id);
