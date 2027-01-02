import { useEffect, useMemo, useState } from "react";
import { allRelationsOf, useFeed } from "@/chart/useRun";
import { dayOf, dayStart, serverNow } from "@/lib/clock";
import { feedOf, type ChartFeed } from "@/lib/feed";
import type { ChartMarker, ConditionValue, Interval, RelationSpan, StrategyOrder } from "@/lib/types";
import { batchVm, checkSource, isCancelled } from "@/vm/client";
import { filledOf, leaderSlice, ordersOf, packBars, warmupStart, type FilledOrder } from "@/vm/run";

// 코드를 차트에 띄운 종목의 마지막 하루에 돌린다(FE-STRAT-07).

export interface PreviewEvent { t: number; kind: "buy" | "sell" | "mark"; label: string }
export interface Preview {
  day: string;
  lines: { name: string; color: string }[];
  markers: ChartMarker[];
  /** 이 코드가 낸 주문. 체결되지 않은 것도 들어 있다. */
  orders: StrategyOrder[];
  conditions: ConditionValue[];
  /** 표식과 체결을 시각 순서로 모은 것. */
  events: PreviewEvent[];
}
export interface PreviewState { preview: Preview | null; problem: string | null; busy: boolean }

const OLDEST_READ = 12; // 옛 봉을 이만큼 나눠 읽어도 모자라면 있는 만큼으로 돌린다

function settled(feed: ChartFeed, signal: AbortSignal): Promise<void> {
  if (feed.status !== "loading") return Promise.resolve();
  return new Promise((resolve, reject) => {
    const stop = feed.subscribe(() => {
      if (feed.status === "loading") return;
      stop();
      resolve();
    });
    signal.addEventListener("abort", () => {
      stop();
      reject(new DOMException("그만둠", "AbortError"));
    }, { once: true });
  });
}

/** 정한 때의 봉과 그 앞의 `extra`개가 모일 때까지 옛 봉을 읽는다. */
async function loadBack(feed: ChartFeed, time: number, extra: number, signal: AbortSignal): Promise<void> {
  await settled(feed, signal);
  for (let count = 0; count < OLDEST_READ && feed.more && !signal.aborted; count += 1) {
    const ahead = feed.bars.lowerBound(time);
    if (feed.bars.length && ahead > 0 && ahead >= extra) return;
    const before = feed.bars.length;
    await feed.loadOlder(Math.min(5000, Math.max(600, extra - ahead)));
    if (feed.bars.length === before) return;
  }
}

export function sortEvents(markers: ChartMarker[], fills: FilledOrder[]): PreviewEvent[] {
  return [
    ...fills.map<PreviewEvent>((fill) => ({ t: fill.filled_t, kind: fill.side, label: `${fill.side === "buy" ? "매수" : "매도"} ${fill.shares.toLocaleString("ko-KR")}주` })),
    ...markers.map<PreviewEvent>((marker) => ({ t: marker.t, kind: "mark", label: marker.label })),
  ].sort((a, b) => a.t - b.t);
}

export function usePreview(source: string | null, code: string | null, interval: Interval): PreviewState {
  const feed = useMemo(() => (code ? feedOf(code, interval) : null), [code, interval]);
  useFeed(feed);
  const [state, setState] = useState<PreviewState>({ preview: null, problem: null, busy: false });
  // 끝난 봉이 늘 때만 다시 돌린다.
  const last = feed && feed.bars.length ? feed.bars.t[feed.bars.length - 1] : 0;
  const status = feed?.status;

  useEffect(() => {
    if (!source || !feed || status === "loading") return;
    const controller = new AbortController();
    const { signal } = controller;
    setState((now) => ({ ...now, busy: true }));
    const finish = (next: Partial<PreviewState>) => !signal.aborted && setState((now) => ({ ...now, ...next, busy: false }));
    const run = async () => {
      const check = await checkSource(source);
      if (signal.aborted || !check.ok) return finish({});
      if (feed.bars.length === 0) return finish({ preview: null, problem: "이 종목은 저장된 시세가 없어서 미리 볼 수 없어요." });
      const day = dayOf(feed.bars.t[feed.bars.length - 1] - 1);
      const start = dayStart(day);
      await loadBack(feed, start, check.warmup_bars, signal);
      const { bars } = feed;
      let to = bars.length;
      if (to && bars.t[to - 1] > serverNow()) to -= 1; // 만들어지는 봉은 뺀다
      const from = warmupStart(bars, bars.lowerBound(start), check);
      if (to <= from) return finish({ preview: null, problem: null });
      const packed = [packBars(bars, feed.code, interval, from, to)];
      let relations: RelationSpan[] | null = null;
      if (check.leader) {
        const leader = feedOf(check.leader.code, interval);
        const keep = leader.subscribe(() => {});
        try {
          await loadBack(leader, bars.t[from], check.warmup_bars, signal);
          if (leader.bars.length === 0) return finish({ preview: null, problem: "기준 종목의 시세가 없어서 미리 볼 수 없어요." });
          packed.push(packBars(leader.bars, leader.code, interval, ...leaderSlice(leader.bars, bars.t[from], bars.t[to - 1], check.warmup_bars)));
        } finally {
          keep();
        }
        if (check.requirements.relations) relations = await allRelationsOf(check.leader.code).catch(() => null);
      }
      const result = await batchVm.call("evaluate", [{ source, code: feed.code, bars: packed, relations, position: null, orders: null }], signal);
      if (!result.ok) return finish({ problem: result.errors[0]?.message ?? "계산하지 못했어요." });
      const markers = result.markers.filter((item) => item.t > start);
      const orders = ordersOf(result, code ?? "").filter((item) => (item.filled_t ?? item.ordered_t) > start);
      finish({
        problem: null,
        preview: {
          day, markers, orders, conditions: result.conditions, events: sortEvents(markers, filledOf(orders)),
          lines: result.plots.map(({ name, color }) => ({ name, color })),
        },
      });
    };
    run().catch((error: unknown) => {
      if (!isCancelled(error) && !signal.aborted) finish({ problem: error instanceof Error ? error.message : "계산하지 못했어요." });
    });
    return () => controller.abort();
  }, [source, feed, interval, last, status]);

  return state;
}
