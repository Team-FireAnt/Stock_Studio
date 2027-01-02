import { useEffect, useMemo, useReducer } from "react";
import { feedOf, type ChartFeed } from "@/lib/feed";
import type { ChartInterval } from "@/lib/types";

/** 겹쳐 그리는 종목과 견주는 지수의 봉. 바탕 차트가 옛 봉을 읽으면 따라 읽는다. */
export function useCompanions(codes: string[], base: ChartFeed, interval: ChartInterval, extended: boolean, version: number): ChartFeed[] {
  const key = codes.join(",");
  const [loaded, bump] = useReducer((count: number) => count + 1, 0);
  // 지수에는 틱이 없다. 틱 차트에서는 견주지 않는다.
  const feeds = useMemo(() => (key ? key.split(",").map((code) => feedOf(code, interval, extended)) : []), [key, interval, extended]);
  useEffect(() => {
    const stops = feeds.map((feed) => feed.subscribe((change) => change !== "last" && bump()));
    return () => stops.forEach((stop) => stop());
  }, [feeds]);
  useEffect(() => {
    const first = base.bars.t[0];
    if (!base.bars.length) return;
    for (const feed of feeds) {
      if (feed.status === "ready" && feed.more && !feed.loadingOlder && feed.bars.length > 0 && feed.bars.t[0] > first) {
        void feed.loadOlder(Math.min(5000, Math.max(600, base.bars.length - feed.bars.length)));
      }
    }
  });
  void version;
  // 봉을 받을 때마다 새 배열을 준다. 바탕 차트가 멈춰 있어도(장이 닫힌 때) 받은 봉을 그린다.
  return useMemo(() => [...feeds], [feeds, loaded]);
}
