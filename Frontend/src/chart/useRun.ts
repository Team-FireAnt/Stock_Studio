import { useCallback, useEffect, useReducer, useRef } from "react";
import { api } from "@/lib/api";
import { serverNow } from "@/lib/clock";
import { feedOf, type ChartFeed } from "@/lib/feed";
import type { CheckResult, RelationHistory, RelationSpan, StrategyOrder } from "@/lib/types";
import { checkSource } from "@/vm/client";
import { ChartRun, type RunOutput } from "@/vm/run";

export interface RunState {
  output: RunOutput | null;
  check: CheckResult | null;
  /** 그리지 못한 까닭. 문장. */
  problem: string | null;
  show: (from: number, to: number) => void;
}

export interface RunOptions {
  orders?: StrategyOrder[] | null;
  /** 기준 종목의 봉을 어디서 읽을지. 없으면 실시간 봉이다. null을 주면 아직 읽는 중이라 기다린다. */
  leaderFeed?: (code: string) => ChartFeed | null;
}

const history = new Map<string, Promise<RelationSpan[] | null>>();

/** 기간 동안의 관계(FE-VM-11). 읽지 못하면 모름(null)이다. */
export function relationsOf(code: string, from: number, to: number): Promise<RelationSpan[] | null> {
  const key = `${code}|${from}|${to}`;
  let answer = history.get(key);
  if (!answer) {
    answer = api.get<RelationHistory>("/api/relations/history", { code, from, to }).then((data) => data.relations);
    answer.catch(() => history.delete(key));
    history.set(key, answer);
    if (history.size > 30) history.delete(history.keys().next().value as string);
  }
  return answer;
}

/** 처음부터 지금까지의 관계. 답은 바뀐 때마다 한 줄이라 길지 않고, 옛 봉을 이어 읽어도 다시 묻지 않는다. */
export function allRelationsOf(code: string): Promise<RelationSpan[] | null> {
  const now = Math.ceil(serverNow() / 3600) * 3600; // 한 시간 동안 같은 답을 쓴다
  return relationsOf(code, 0, now + 86_400);
}

/**
 * 코드를 차트의 봉에 돌린다. 보이는 구간은 `show`로 알린다.
 * 코드가 바뀌면 새 값이 올 때까지 앞의 값을 그대로 둬서 선이 깜빡이지 않게 한다.
 */
export function useRun(source: string | null, feed: ChartFeed | null, options: RunOptions = {}): RunState {
  const [, redraw] = useReducer((count: number) => count + 1, 0);
  const run = useRef<ChartRun | null>(null);
  const view = useRef<[number, number] | null>(null);
  const state = useRef<{ output: RunOutput | null; check: CheckResult | null; problem: string | null; feed: ChartFeed | null }>({ output: null, check: null, problem: null, feed: null });
  const { orders, leaderFeed } = options;
  const latestLeader = useRef(leaderFeed);
  latestLeader.current = leaderFeed;

  if (state.current.feed !== feed) {
    state.current = { output: null, check: state.current.check, problem: null, feed };
    view.current = null;
  }

  useEffect(() => {
    if (!source || !feed) {
      state.current = { output: null, check: null, problem: null, feed };
      redraw();
      return;
    }
    let alive = true;
    let current: ChartRun | null = null;
    let frame = 0;
    const update = () => {
      if (frame || !alive) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (!alive || !current) return;
        if (current.output) state.current.output = current.output;
        state.current.problem = current.problem;
        redraw();
      });
    };
    void (async () => {
      try {
        const check = await checkSource(source);
        if (!alive) return;
        if (!check.ok) {
          state.current = { ...state.current, output: null, check, problem: check.errors[0]?.message ?? "코드에 틀린 곳이 있어요." };
          redraw();
          return;
        }
        let relations: RelationSpan[] | null = null;
        if (check.requirements.relations && check.leader) {
          relations = await allRelationsOf(check.leader.code).catch(() => null);
          if (!alive) return;
        }
        const readLeader = latestLeader.current;
        const leader = !check.leader ? null : readLeader ? readLeader(check.leader.code) : feedOf(check.leader.code, feed.interval);
        if (check.leader && !leader) return; // 봉을 읽으면 leaderFeed가 바뀌어 다시 불린다
        state.current.check = check;
        current = new ChartRun({ source, check, feed, leader, relations, orders: check.requirements.fills ? orders ?? null : null }, update);
        run.current = current;
        if (view.current) current.show(...view.current);
      } catch (error) {
        if (!alive) return;
        state.current.problem = error instanceof Error ? error.message : "계산하지 못했어요.";
        redraw();
      }
    })();
    return () => {
      alive = false;
      cancelAnimationFrame(frame);
      current?.destroy();
      if (run.current === current) run.current = null;
    };
  }, [source, feed, orders, leaderFeed]);

  const show = useCallback((from: number, to: number) => {
    view.current = [from, to];
    run.current?.show(from, to);
  }, []);

  return { output: state.current.output, check: state.current.check, problem: state.current.problem, show };
}

/** 봉이 붙거나 바뀔 때 다시 그린다. 마지막 봉의 값만 바뀐 것은 차트가 따로 그린다. */
export function useFeed(feed: ChartFeed | null): number {
  const [version, bump] = useReducer((count: number) => count + 1, 0);
  useEffect(() => {
    if (!feed) return;
    let loading = feed.loadingOlder;
    return feed.subscribe((change) => {
      if (change === "last" && loading === feed.loadingOlder) return;
      loading = feed.loadingOlder;
      bump();
    });
  }, [feed]);
  return version;
}
