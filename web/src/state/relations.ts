import { useCallback, useEffect, useState } from 'react';
import { ApiError, type ApiState } from '../api/client';
import { fetchRelations, type TeamGraph } from '../api/relations';
import type { Graph, GraphEdge, GraphNode } from '../api/types';

/** 한 그림에 그리는 납품 회사의 수. 더 많으면 이름이 겹쳐 읽기 어렵다. 나머지는 목록에 나온다 */
export const DRAWN = 9;
/** 납품하는 회사와 납품받는 회사가 다 있을 때, 한쪽이 많아도 다른 쪽에 남겨 두는 자리 */
const KEPT = [4, 5];

export const NOTES = {
  found: '공시에서 자동으로 읽은 납품 계약이에요. 기간이 끝나거나 해지된 계약은 빠져 있어요.',
  none: '지금 알려진 납품 계약이 없어요.',
  unknown: '이 종목은 관계 데이터에 없어요.',
};

const nodeOf = (code: string, name: string): GraphNode =>
  ({ id: code, kind: 'stock', name, symbol: code, change_pct: null, t: null, link: '' });

/**
 * 시세 서버의 공급 관계(#88)를 화면의 모양으로. 서버가 주지 않는 등락률, 테마, 공시는 지어내지 않고 비워 둔다.
 * 회사 목록에 없어 이름을 모르는 종목의 선은 그릴 곳이 없으므로 뺀다.
 * 회사는 공시에 적힌 키워드가 있는 곳을 앞에, 그 안에서는 하루 등락률이 가운데 회사와 비슷했던 곳을 앞에 둔다.
 * 그림에는 그 순서로 DRAWN 곳을 그린다. 키워드와 함께 움직인 기록도 이름을 아는 회사의 것만 남긴다.
 */
export function graphOf(team: TeamGraph, at: number): Graph {
  const { center } = team;
  const named = new Map(team.nodes.map((n) => [n.code, n.name]));
  if (!named.has(center)) named.set(center, center);
  const edges: GraphEdge[] = (team.edges ?? [])
    .filter((e) => named.has(e.from) && named.has(e.to))
    .map(({ from, to, kind, label, source, link, since = '' }) =>
      ({ id: `${from}>${to}`, from, to, kind, label, source, link, checked: '', since, verified: true }));
  const linked = new Set(edges.flatMap((e) => [e.from, e.to]));
  const keywords = (team.keywords ?? [])
    .map(({ name, contracts }) => ({ name, contracts: contracts.filter((c) => linked.has(c.from) && linked.has(c.to)) }))
    .filter((k) => k.contracts.length > 0);
  const pairs = (team.co_movement?.pairs ?? []).filter((p) => linked.has(p.from) && linked.has(p.to));
  const worded = new Set(keywords.flatMap((k) => k.contracts.flatMap((c) => [c.from, c.to])));
  const scoreOf = (code: string) => pairs.find((p) => p.from === code || p.to === code)?.score ?? -2;
  const partners = [...named.keys()].filter((code) => code !== center && linked.has(code))
    .sort((a, b) => Number(worded.has(b)) - Number(worded.has(a)) || scoreOf(b) - scoreOf(a));
  const sides = [true, false].map((sells) => partners.filter((code) => edges.some((e) => e.from === code && e.to === center) === sells));
  const drawn = sides.every((side) => side.length > 0)
    ? sides.flatMap((side, i) => side.slice(0, Math.max(KEPT[i]!, DRAWN - sides[1 - i]!.length)))
    : partners.slice(0, DRAWN);
  return {
    center, at, edges,
    nodes: [center, ...partners].map((code) => nodeOf(code, named.get(code)!)),
    folded: partners.filter((code) => !drawn.includes(code)),
    note: team.edges === null ? NOTES.unknown : partners.length ? NOTES.found : NOTES.none,
    contracts: team.contracts?.filter((c) => linked.has(c.from) && linked.has(c.to)),
    keywords,
    moves: team.co_movement ? { ...team.co_movement, pairs } : team.co_movement,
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
