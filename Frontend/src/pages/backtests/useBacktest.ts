import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useQuery } from "@/lib/query";
import type { Backtest, BacktestListItem } from "@/lib/types";
import { useUser } from "@/lib/user";
import { KEYS, onBacktest, type BacktestProgress } from "@/lib/user-socket";

// 백테스트의 목록과 하나. 도는 동안의 진행은 실시간으로 받고, 놓치면 다시 물어 맞춘다(FE-BT-03).

export interface BacktestList { backtests: BacktestListItem[]; count: number; limit: number }
const ASK_AGAIN = 4_000;

export function useBacktests() {
  const user = useUser();
  const query = useQuery<BacktestList>(user ? KEYS.backtests : null, () => api.get(KEYS.backtests), { fresh: 5_000 });
  const running = query.data?.backtests.find((item) => item.status === "running") ?? null;
  const progress = useProgress(running?.id ?? null);
  useEvery(running !== null, query.reload);
  return { query, running, progress };
}

export function useBacktest(id: number | null) {
  const user = useUser();
  const key = user && id !== null ? `${KEYS.backtests}/${id}` : null;
  const query = useQuery<Backtest>(key, () => api.get(`${KEYS.backtests}/${id}`), { fresh: 600_000 });
  const live = useProgress(id);
  const running = query.data?.status === "running";
  useEvery(running, query.reload);
  const data = query.data;
  const backtest = useMemo<Backtest | undefined>(() => (
    data && running && live?.status === "running" ? { ...data, progress: Math.max(data.progress, live.progress), queue_ahead: live.queue_ahead } : data
  ), [data, running, live]);
  return { backtest, error: query.error, reload: query.reload };
}

function useProgress(id: number | null): BacktestProgress | null {
  const [progress, setProgress] = useState<BacktestProgress | null>(null);
  useEffect(() => {
    setProgress(null);
    return id === null ? undefined : onBacktest((next) => next.id === id && setProgress(next));
  }, [id]);
  return progress;
}

function useEvery(on: boolean, run: () => unknown): void {
  useEffect(() => {
    if (!on) return;
    const timer = setInterval(() => void run(), ASK_AGAIN);
    return () => clearInterval(timer);
  }, [on, run]);
}
