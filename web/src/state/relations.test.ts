import { describe, expect, it } from 'vitest';
import type { TeamGraph } from '../api/relations';
import { DRAWN, graphOf, NOTES } from './relations';

type TeamEdge = NonNullable<TeamGraph['edges']>[number];
const edge = (from: string, to: string, label = '장비'): TeamEdge =>
  ({ from, to, kind: 'supplies', label, source: '공시', link: 'https://example.com/1' });

const team: TeamGraph = {
  center: '000660',
  nodes: [{ code: '000660', name: 'SK하이닉스' }, { code: '042700', name: '한미반도체' }, { code: '095610', name: '테스' }, { code: '005930', name: '삼성전자' }],
  edges: [edge('095610', '000660'), edge('042700', '000660', '본더'), edge('000660', '005930', '메모리')],
};

describe('공급 관계를 화면의 모양으로', () => {
  const graph = graphOf(team, 100);

  it('가운데 종목이 맨 앞이고 그 뒤는 서버가 준 순서다', () => {
    expect(graph.nodes.map((n) => n.id)).toEqual(['000660', '042700', '095610', '005930']);
    expect(graph.nodes[1]).toEqual({ id: '042700', kind: 'stock', name: '한미반도체', symbol: '042700', change_pct: null, t: null, link: '' });
  });

  it('선은 받은 그대로이고 id 만 붙인다', () => {
    expect(graph.edges[0]).toMatchObject({ id: '095610>000660', from: '095610', to: '000660', kind: 'supplies', label: '장비', source: '공시', since: '' });
    expect(graph).toMatchObject({ center: '000660', at: 100, folded: [], note: NOTES.found });
  });

  it('이름을 모르는 종목의 선은 뺀다', () => {
    const { nodes, edges } = graphOf({ ...team, edges: [...team.edges!, edge('999999', '000660')] }, 0);
    expect(nodes).toHaveLength(4);
    expect(edges.every((e) => e.from !== '999999')).toBe(true);
  });

  it('찾아봤는데 없는 것과 모르는 종목을 나눠 말한다', () => {
    expect(graphOf({ center: '000660', nodes: [{ code: '000660', name: 'SK하이닉스' }], edges: [] }, 0).note).toBe(NOTES.none);
    const unknown = graphOf({ center: '123456', nodes: [], edges: null }, 0);
    expect(unknown.note).toBe(NOTES.unknown);
    expect(unknown.nodes.map((n) => n.name)).toEqual(['123456']);
  });

  it('회사가 많으면 앞의 것만 그리고 나머지는 접는다', () => {
    const codes = Array.from({ length: DRAWN + 2 }, (_, i) => String(100_001 + i));
    const many = graphOf({
      center: '000660',
      nodes: [{ code: '000660', name: 'SK하이닉스' }, ...codes.map((code) => ({ code, name: code }))],
      edges: codes.map((code) => edge(code, '000660')),
    }, 0);
    expect(many.folded).toEqual(codes.slice(DRAWN));
    expect(many.nodes).toHaveLength(DRAWN + 3);
  });
});

describe('키워드와 함께 움직인 기록', () => {
  const pair = (from: string, score: number | null) =>
    ({ from, to: '000660', score, hit_days: score === null ? null : ['2026-06-09'], miss_days: score === null ? null : [] });
  const full: TeamGraph = {
    ...team,
    edges: team.edges!.map((e, i) => ({ ...e, since: `2026-05-0${i + 1}` })),
    keywords: [
      { name: '반도체 장비', contracts: [{ from: '095610', to: '000660', content: '장비', link: 'https://example.com/2', since: '2026-05-01' }] },
      { name: '모르는 회사', contracts: [{ from: '999999', to: '000660', content: null, link: '', since: '2026-05-01' }] },
    ],
    co_movement: { started_on: '2026-12-01', window_days: 120, threshold: 0.3, pairs: [pair('042700', 0.6), pair('095610', null), pair('999999', 0.9)] },
  };
  const graph = graphOf(full, 0);

  it('처음 알려진 날을 선에 적는다', () => {
    expect(graph.edges.map((e) => e.since)).toEqual(['2026-05-01', '2026-05-02', '2026-05-03']);
  });

  it('이름을 아는 회사의 것만 남긴다', () => {
    expect(graph.keywords?.map((k) => k.name)).toEqual(['반도체 장비']);
    expect(graph.moves?.pairs.map((p) => p.from)).toEqual(['042700', '095610']);
    expect(graph.moves).toMatchObject({ started_on: '2026-12-01', window_days: 120, threshold: 0.3 });
  });

  it('키워드가 있는 회사가 앞이고, 그 안에서는 등락이 비슷했던 회사가 앞이다', () => {
    expect(graph.nodes.map((n) => n.id)).toEqual(['000660', '095610', '042700', '005930']);
  });

  it('서버가 주지 않은 것과 쓸 점수가 없는 것을 나눈다', () => {
    expect(graphOf(team, 0)).toMatchObject({ keywords: [], moves: undefined });
    expect(graphOf({ ...team, keywords: null, co_movement: null }, 0)).toMatchObject({ keywords: [], moves: null });
  });

  it('양쪽이 다 있으면 한쪽이 많아도 다른 쪽의 자리를 남긴다', () => {
    const sellers = Array.from({ length: 12 }, (_, i) => `1000${String(i).padStart(2, '0')}`);
    const buyers = Array.from({ length: 6 }, (_, i) => `2000${String(i).padStart(2, '0')}`);
    const many = graphOf({
      center: '000660',
      nodes: [{ code: '000660', name: 'SK하이닉스' }, ...[...sellers, ...buyers].map((code) => ({ code, name: code }))],
      edges: [...sellers.map((code) => edge(code, '000660')), ...buyers.map((code) => edge('000660', code))],
    }, 0);
    const drawn = many.nodes.map((n) => n.id).filter((id) => id !== '000660' && !many.folded.includes(id));
    expect(drawn.filter((id) => sellers.includes(id))).toHaveLength(4);
    expect(drawn.filter((id) => buyers.includes(id))).toHaveLength(5);
  });
});
