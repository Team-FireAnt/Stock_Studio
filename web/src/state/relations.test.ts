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
