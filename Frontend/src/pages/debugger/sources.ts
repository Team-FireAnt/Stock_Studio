import { useEffect, useMemo, useRef, useState } from "react";
import { relationsOf } from "@/chart/useRun";
import { api } from "@/lib/api";
import { at, dayOf, dayStart } from "@/lib/clock";
import { rangeFeed, type RangeFeed } from "@/lib/feed";
import { useQuery } from "@/lib/query";
import type { BarsAnswer, CheckResult, Evaluated, Interval, RelationSpan } from "@/lib/types";
import { isCancelled } from "@/vm/client";
import { Judge, type JudgePosition } from "@/vm/judge";

// 디버거가 읽는 봉과 계산. 백테스트는 다시 돌리지 않는다(FE-DBG-02).

/** 지표의 앞쪽에 넣을 봉까지 읽으려면 언제부터 읽어야 하는지(FE-VM-13). 아직 모르면 null이다. */
function useStart(code: string | null, interval: Interval, from: string, check: CheckResult | null): number | null {
  const first = dayStart(from) + 1;
  const count = !check ? null : check.ok ? check.warmup_bars : 0;
  const query = useQuery<BarsAnswer>(
    code && count ? `/api/bars?code=${code}&interval=${interval}&count=${count}&before=${first}` : null,
    () => api.get("/api/bars", { code, interval, count: count ?? 0, before: first }), { fresh: 3_600_000 },
  );
  if (!code || count === null) return null;
  if (count === 0 || query.error) return first; // 앞쪽 봉을 읽지 못하면 있는 만큼만 넣는다
  if (!query.data) return null;
  const earliest = query.data.rows[0]?.[0];
  if (earliest === undefined) return first;
  return check?.warmup_from_day_start ? dayStart(dayOf(earliest - 1)) + 1 : earliest;
}

/** 거래한 종목과 기준 종목의 봉. 기간 앞의 지표용 봉까지 읽는다. */
export function useReplayFeeds(code: string, leader: string | null, interval: Interval, from: string, to: string, check: CheckResult | null): { feed: RangeFeed | null; leaderFeed: RangeFeed | null } {
  const end = at(to, 20);
  const start = useStart(code, interval, from, check);
  const leaderStart = useStart(leader, interval, from, check);
  return {
    feed: useMemo(() => (start === null ? null : rangeFeed(code, interval, start, end)), [code, interval, start, end]),
    leaderFeed: useMemo(() => (leader === null || leaderStart === null ? null : rangeFeed(leader, interval, leaderStart, end)), [leader, interval, leaderStart, end]),
  };
}

export interface Judged { at: number; evaluated: Evaluated | null; problem: string | null }

/** 멈춘 봉의 조건 값. 새 값이 올 때까지는 앞의 것을 그대로 준다. */
export function useJudge({ source, check, feed, leaderFeed, leader, version, index, holding, playing }: {
  source: string; check: CheckResult | null; feed: RangeFeed | null; leaderFeed: RangeFeed | null; leader: string | null; version: string;
  index: number; holding: JudgePosition; playing: boolean;
}): Judged | null {
  const [judged, setJudged] = useState<Judged | null>(null);
  const needsRelations = check?.requirements.relations === true && leader !== null;
  const relations = useRelations(needsRelations ? leader : null, feed);
  const judge = useMemo(() => {
    if (!check?.ok || !feed || (leader !== null && !leaderFeed) || (needsRelations && relations === undefined)) return null;
    return new Judge({ source, check, feed, leader: leaderFeed, relations: relations ?? null });
  }, [source, check, feed, leaderFeed, leader, relations, needsRelations]);
  useEffect(() => () => judge?.close(), [judge]);
  const position = useRef(holding);
  position.current = holding;
  const key = holding ? `${holding.shares}|${holding.average}` : "";
  const ready = judge !== null && feed!.bars.length > 0 && (leaderFeed === null || leaderFeed.status === "ready");
  useEffect(() => {
    if (!ready || index < 0) return;
    const controller = new AbortController();
    judge.at(index, position.current, playing, controller.signal).then((evaluated) => {
      if (!controller.signal.aborted) setJudged({ at: index, evaluated: evaluated.ok ? evaluated : null, problem: evaluated.ok ? null : evaluated.errors[0]?.message ?? "조건을 계산하지 못했어요." });
    }).catch((error: unknown) => {
      if (!isCancelled(error) && !controller.signal.aborted) setJudged({ at: index, evaluated: null, problem: error instanceof Error ? error.message : "조건을 계산하지 못했어요." });
    });
    return () => controller.abort();
  }, [judge, ready, index, key, playing, version]);
  return judged;
}

/** 기간 동안의 관계. 읽는 동안에는 undefined, 읽지 못하면 null(모름)이다. */
function useRelations(leader: string | null, feed: RangeFeed | null): RelationSpan[] | null | undefined {
  const [state, setState] = useState<{ key: string; relations: RelationSpan[] | null } | null>(null);
  const key = leader && feed ? `${leader}|${feed.from}|${feed.to}` : null;
  useEffect(() => {
    if (!key || !leader || !feed) return;
    let alive = true;
    relationsOf(leader, feed.from, feed.to).catch(() => null).then((relations) => alive && setState({ key, relations }));
    return () => {
      alive = false;
    };
  }, [key, leader, feed]);
  return key === null ? null : state?.key === key ? state.relations : undefined;
}

/**
 * 봉을 넘길 때마다 바뀌는 것을 하나씩만 물어본다. 묻는 동안 또 바뀌면 마지막 것만 다시 묻는다.
 * 새 답이 올 때까지는 앞의 답을 그대로 준다.
 */
export function useLatest<Answer>(key: string | null, read: () => Promise<Answer>): { data: Answer | null; error: unknown; key: string | null } {
  const [state, setState] = useState<{ data: Answer | null; error: unknown; key: string | null }>({ data: null, error: null, key: null });
  const latest = useRef({ key, read });
  latest.current = { key, read };
  const busy = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  useEffect(() => {
    if (key === null || busy.current) return;
    const ask = async () => {
      busy.current = true;
      for (;;) {
        const { key: asked, read: go } = latest.current;
        if (asked === null || !alive.current) break;
        try {
          const data = await go();
          if (alive.current) setState({ data, error: null, key: asked });
        } catch (error) {
          if (alive.current) setState({ data: null, error, key: asked });
        }
        if (latest.current.key === asked) break;
      }
      busy.current = false;
    };
    void ask();
  }, [key]);
  return state;
}
