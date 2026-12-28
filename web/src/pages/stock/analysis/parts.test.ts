import { describe, expect, it } from 'vitest';
import type { Graph, GraphEdge, GraphNode } from '../../../api/types';
import { drawable, firstPick, near, nodeOf, orderOf, partsOf, tiesWith } from './parts';

const node = (id: string, kind: GraphNode['kind'], change_pct: number | null = 1): GraphNode =>
  ({ id, kind, name: id, symbol: kind === 'stock' ? id : null, change_pct, t: null, link: '' });
const edge = (kind: GraphEdge['kind'], from: string, to: string, label = ''): GraphEdge =>
  ({ id: `${from}>${to}:${label}`, from, to, kind, label, source: '', link: '', checked: '', since: '', verified: true });

/** 하이닉스를 가운데 둔 작은 그래프. 한미는 납품도 하고 테마도 같고, 와이씨는 테마만 같다 */
const graph: Graph = {
  center: '하이닉스', at: 0, note: '', folded: [],
  nodes: [
    node('하이닉스', 'stock'), node('유니', 'stock', null), node('한미', 'stock'), node('와이씨', 'stock'), node('고객', 'stock'),
    node('HBM', 'theme'), node('장비', 'theme'), node('코스피', 'market'), node('공시1', 'event'), node('뉴스1', 'event'), node('공시2', 'event'),
  ],
  edges: [
    edge('supplies', '유니', '하이닉스', '테스터'), edge('supplies', '한미', '하이닉스', '본더'), edge('supplies', '하이닉스', '고객', '메모리'),
    edge('theme', '하이닉스', 'HBM'), edge('theme', '한미', 'HBM'), edge('theme', '와이씨', 'HBM'),
    edge('theme', '하이닉스', '장비'), edge('theme', '한미', '장비'), edge('theme', '와이씨', '장비'),
    edge('market', '하이닉스', '코스피'), edge('event', '공시1', '하이닉스'), edge('event', '뉴스1', '하이닉스'), edge('event', '공시2', '한미'),
  ],
};
const parts = partsOf(graph);
const names = (nodes: GraphNode[] | undefined) => nodes?.map((n) => n.id);

it('종목은 한 묶음에만 들어간다. 납품이 테마보다 먼저다', () => {
  expect(names(parts.suppliers.nodes)).toEqual(['유니', '한미']);
  expect(names(parts.customers.nodes)).toEqual(['고객']);
  expect(parts.peers.map((g) => [g.title, names(g.nodes)])).toEqual([['같은 테마 HBM', ['와이씨']]]);
});

it('공시와 뉴스는 이야기하는 종목에 딸린다', () => {
  expect(names(parts.events.get('하이닉스'))).toEqual(['공시1', '뉴스1']);
  expect(names(parts.events.get('한미'))).toEqual(['공시2']);
});

it('두 종목 사이의 관계는 납품, 테마 순이다', () => {
  expect(tiesWith(parts, '한미').map((t) => t.theme?.id ?? t.edge.label)).toEqual(['본더', 'HBM', '장비']);
  expect(tiesWith(parts, '고객').map((t) => t.edge.label)).toEqual(['메모리']);
});

describe('과거 기록에서 앞에 두는 종목', () => {
  const order = (other: string, swap: boolean) =>
    orderOf(parts, graph.nodes.find((n) => n.id === other)!, tiesWith(parts, other), swap).map((n) => n.id);
  it('납품이면 사는 회사다', () => {
    expect(order('한미', false)).toEqual(['하이닉스', '한미']);
    expect(order('고객', false)).toEqual(['고객', '하이닉스']);
  });
  it('테마만 같으면 보고 있는 종목이다', () => expect(order('와이씨', false)).toEqual(['하이닉스', '와이씨']));
  it('바꾸면 거꾸로 본다', () => {
    expect(order('한미', true)).toEqual(['한미', '하이닉스']);
    expect(order('고객', true)).toEqual(['하이닉스', '고객']);
  });
});

describe('가리킨 것과 이어진 것', () => {
  const missing = (id: string, ids: string[]) => ids.filter((x) => !near(parts, id).has(x));
  it('종목을 가리키면 그 종목의 선과 반대쪽 끝이 남는다', () => {
    expect(missing('한미', ['한미', '하이닉스', 'HBM', '장비', '공시2', '한미>하이닉스:본더'])).toEqual([]);
    expect(missing('한미', ['유니', '와이씨', '코스피', '하이닉스>코스피:'])).toHaveLength(4);
  });
  it('테마로만 이어진 종목은 테마를 지나 가운데 종목까지 남는다', () => {
    expect(near(parts, '와이씨>HBM:')).toEqual(new Set(['와이씨>HBM:', '와이씨', 'HBM', '하이닉스>HBM:', '하이닉스']));
  });
  it('공시를 가리키면 그 종목까지만 남는다', () => {
    expect(near(parts, '공시2')).toEqual(new Set(['공시2', '공시2>한미:', '한미']));
  });
});

it('어느 선을 눌러도 가운데가 아닌 쪽을 고른다', () => {
  const pick = (id: string) => nodeOf(graph.edges.find((e) => e.id === id)!, graph.center);
  expect(pick('한미>하이닉스:본더')).toBe('한미');
  expect(pick('하이닉스>고객:메모리')).toBe('고객');
  expect(pick('와이씨>HBM:')).toBe('와이씨');
  expect(pick('하이닉스>HBM:')).toBe('HBM');
  expect(pick('공시2>한미:')).toBe('공시2');
});

describe('자리가 없어서 그림에서 뺀 납품사', () => {
  const crowded: Graph = {
    ...graph, folded: ['심텍', '티엘비'],
    nodes: [...graph.nodes, node('심텍', 'stock'), node('티엘비', 'stock')],
    edges: [...graph.edges, edge('supplies', '심텍', '하이닉스', '기판'), edge('supplies', '티엘비', '하이닉스', '기판'), edge('supplies', '심텍', '고객', '기판')],
  };
  const drawn = (picked?: string) => {
    const { nodes, edges } = drawable(crowded, picked);
    const ids = names(nodes)!;
    expect(edges.every((e) => ids.includes(e.from) && ids.includes(e.to))).toBe(true); // 끝이 없는 선은 그릴 수 없다
    return ids.filter((id) => ['유니', '한미', '고객', '심텍', '티엘비'].includes(id));
  };
  it('목록에는 있고 그림에는 없다', () => {
    expect(names(partsOf(crowded).suppliers.nodes)).toEqual(['유니', '한미', '심텍', '티엘비']);
    expect(drawn()).toEqual(['유니', '한미', '고객']);
    expect(drawn('한미')).toEqual(['유니', '한미', '고객']);
  });
  it('고르면 그리고, 맨 뒤의 납품사가 자리를 내준다', () => expect(drawn('티엘비')).toEqual(['유니', '한미', '티엘비']));
  it('자리를 내준 납품사의 공시도 그림에서 빠진다', () => {
    const noticed = { ...crowded, nodes: [...crowded.nodes, node('공시3', 'event')], edges: [...crowded.edges, edge('event', '공시3', '고객')] };
    const events = (picked?: string) => names(drawable(noticed, picked).nodes.filter((n) => n.kind === 'event'));
    expect(events()).toEqual(['공시1', '뉴스1', '공시2', '공시3']);
    expect(events('티엘비')).toEqual(['공시1', '뉴스1', '공시2']);
  });
});

describe('처음에 골라 둘 것', () => {
  it('시세가 있는 종목 가운데 첫째다', () => {
    expect(firstPick(partsOf({ ...graph, nodes: graph.nodes.filter((n) => n.id !== '고객') }))?.id).toBe('한미');
  });
  it('종목이 없으면 테마, 테마도 없으면 시장이다', () => {
    const only = (...ids: string[]) =>
      firstPick(partsOf({ ...graph, nodes: graph.nodes.filter((n) => ids.includes(n.id)) }))?.id;
    expect(only('하이닉스', 'HBM', '코스피')).toBe('HBM');
    expect(only('하이닉스', '코스피')).toBe('코스피');
    expect(only('하이닉스')).toBeUndefined();
  });
});
