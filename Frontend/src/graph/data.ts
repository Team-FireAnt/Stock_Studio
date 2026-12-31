import { useCallback, useEffect, useRef, useState } from "react";
import { api, withParams } from "@/lib/api";
import { useQuery, type Query } from "@/lib/query";
import { createSavedStore } from "@/lib/store";
import type { Graph, NodeType, Relations } from "@/lib/types";
import { watchGraph } from "@/lib/user-socket";
import { mergeGraphs, MORE, typeOf, type Switches } from "./model";

// 그래프를 읽는 길. 그림은 `/api/graph`(관계 명세 10.2)로만 그리고, 거기에 없는 계약과 함께 움직인 날은 `/api/relations`에서 읽는다.

/** 켜고 끈 관계의 종류. 이 브라우저에 남는다. */
export const switches = createSavedStore<Switches>("graph:kinds", {});

/** 종류마다 더 읽을 수. */
export type More = Readonly<Record<string, number>>;
const NOTHING: More = {};
const LONG = 3_600_000;

/** `at`을 주면 그때까지 알려진 것만 온다. 더 읽는 동안에는 앞의 그림을 그대로 둔다. */
export function useGraph(id: string | null, at?: string, more: More = NOTHING): Query<Graph> {
  const kinds = Object.entries(more);
  const params = { id, at };
  const key = id && [withParams("/api/graph", params), ...kinds.map(([kind, limit]) => `${kind}:${limit}`)].join("|");
  const query = useQuery<Graph>(key, async () => {
    const [base, ...rest] = await Promise.all([api.get<Graph>("/api/graph", params), ...kinds.map(([kind, limit]) => api.get<Graph>("/api/graph", { ...params, kind, limit }))]);
    return mergeGraphs(base, rest);
  }, { fresh: at ? LONG : 60_000 });
  const before = useRef<{ of: string; data: Graph } | null>(null);
  const of = `${id}|${at}`;
  if (query.data) before.current = { of, data: query.data };
  const data = query.data ?? (before.current?.of === of ? before.current.data : undefined);
  return { ...query, data };
}

/** 처음부터 더 읽을 종류. 서버는 최근 사건만 먼저 주는데, 이슈와 사건은 옛것까지 있어야 차례가 보인다(관계 명세 10.1). */
const FROM_START: Partial<Record<NodeType, More>> = { issue: { part_of: MORE, next: MORE }, event: { next: MORE } };

/** 종류마다 더 읽을 수. 가운데가 바뀌면 처음으로 돌아간다. */
export function useMore(center: string): [More, (kind: string) => void] {
  const [state, setState] = useState<{ center: string; more: More } | null>(null);
  const more = state?.center === center ? state.more : FROM_START[typeOf(center)] ?? NOTHING;
  return [more, (kind) => setState({ center, more: { ...more, [kind]: (more[kind] ?? 0) + MORE } })];
}

/** 상장사를 가운데 둔 때만 읽는다. */
export function useRelations(code: string | null, t?: number): Query<Relations> {
  const params = { code, t };
  return useQuery<Relations>(code && withParams("/api/relations", params), () => api.get<Relations>("/api/relations", params), { fresh: t ? LONG : 60_000 });
}

/** 지금의 그래프를 보고 있으면 바뀔 때 다시 읽는다. */
export function useWatchedGraph(id: string | null): void {
  useEffect(() => (id ? watchGraph(id) : undefined), [id]);
}

export interface Path { center: string; go: (id: string) => void; step: (by: 1 | -1) => void; hasBefore: boolean; hasAfter: boolean }
/** 그림 안에서 지나온 길. 탭을 떠나면 사라지고 처음 것으로 돌아온다(FE-GRAPH-05). 다른 종목으로 바뀌면 부르는 쪽이 `key`로 새로 만든다. */
export function usePath(first: string): Path {
  const [path, setPath] = useState({ ids: [first], at: 0 });
  const go = useCallback((id: string) => setPath((now) => (now.ids[now.at] === id ? now : { ids: [...now.ids.slice(0, now.at + 1), id], at: now.at + 1 })), []);
  const step = useCallback((by: 1 | -1) => setPath((now) => ({ ...now, at: Math.max(0, Math.min(now.ids.length - 1, now.at + by)) })), []);
  return { center: path.ids[path.at], go, step, hasBefore: path.at > 0, hasAfter: path.at < path.ids.length - 1 };
}
