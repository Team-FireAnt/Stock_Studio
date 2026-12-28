import { useCallback, useEffect, useState } from 'react';
import { ApiError, type ApiState } from '../api/client';
import { fetchRelations, type TeamGraph } from '../api/relations';
import type { Graph, GraphEdge, GraphNode } from '../api/types';

/** 한 그림에 그리는 납품 회사의 수. 더 많으면 이름이 겹쳐 읽기 어렵다. 나머지는 목록에 나온다 */
export const DRAWN = 9;

export const NOTES = {
  found: '공시에서 자동으로 읽은 납품 계약이에요. 해지된 계약은 아직 반영되지 않아서, 끝난 관계가 계약 종료일까지 보일 수 있어요.',
  none: '지금 알려진 납품 계약이 없어요.',
  unknown: '이 종목은 관계 데이터에 없어요.',
};

const nodeOf = (code: string, name: string): GraphNode =>
  ({ id: code, kind: 'stock', name, symbol: code, change_pct: null, t: null, link: '' });

/**
 * 시세 서버의 공급 관계(#88)를 화면의 모양으로. 서버가 주지 않는 등락률, 테마, 공시는 지어내지 않고 비워 둔다.
 * 회사 목록에 없어 이름을 모르는 종목의 선은 그릴 곳이 없으므로 뺀다.
 * 서버가 since(알려진 날)도 주지만 화면은 쓰지 않는다. 그림에는 서버가 준 순서대로 DRAWN 곳을 그린다.
 */
export function graphOf(team: TeamGraph, at: number): Graph {
  const { center } = team;
  const named = new Map(team.nodes.map((n) => [n.code, n.name]));
  if (!named.has(center)) named.set(center, center);
  const edges: GraphEdge[] = (team.edges ?? [])
    .filter((e) => named.has(e.from) && named.has(e.to))
    .map(({ from, to, kind, label, source, link }) =>
      ({ id: `${from}>${to}`, from, to, kind, label, source, link, checked: '', since: '', verified: true }));
  const linked = new Set(edges.flatMap((e) => [e.from, e.to]));
  const partners = [...named.keys()].filter((code) => code !== center && linked.has(code));
  return {
    center, at, edges,
    nodes: [center, ...partners].map((code) => nodeOf(code, named.get(code)!)),
    folded: partners.slice(DRAWN),
    note: team.edges === null ? NOTES.unknown : partners.length ? NOTES.found : NOTES.none,
  };
}

interface Read {
  symbol: string;
  data: Graph | undefined;
  error: ApiError | null;
}

/** 종목 하나의 공급 관계. 물을 때 한 번 읽는다 */
export function useRelations(symbol: string): ApiState<Graph> {
  const [read, setRead] = useState<Read>({ symbol, data: undefined, error: null });
  const reload = useCallback(async () => {
    try {
      const data = graphOf(await fetchRelations(symbol), Math.floor(Date.now() / 1_000));
      setRead({ symbol, data, error: null });
    } catch (e) {
      const error = e instanceof ApiError ? e : new ApiError(String(e), 0);
      setRead((prev) => ({ symbol, data: prev.symbol === symbol ? prev.data : undefined, error }));
    }
  }, [symbol]);
  useEffect(() => void reload(), [reload]);

  const now = read.symbol === symbol ? read : { symbol, data: undefined, error: null };
  const set = useCallback<ApiState<Graph>['set']>(
    (next) => setRead((prev) => (prev.symbol !== symbol ? prev : { ...prev, data: typeof next === 'function' ? next(prev.data) : next })),
    [symbol],
  );
  return { data: now.data, error: now.error, loading: !now.data && !now.error, reload, set };
}
