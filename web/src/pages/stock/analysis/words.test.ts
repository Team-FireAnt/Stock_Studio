import { expect, it } from 'vitest';
import type { EdgeHistory, Graph, GraphEdge, GraphNode } from '../../../api/types';
import { kstEpoch } from '../../../format';
import { partsOf } from './parts';
import { josa, noteOf, recordLine, unchecked } from './words';

it('회사 이름을 읽는 소리에 맞춰 조사를 붙인다', () => {
  const said = ['한미반도체', '심텍', 'ISC', 'HMM', 'NAVER', 'S-Oil', 'KT&G', '삼성E&A'].map((n) => josa(n, '이', '가'));
  expect(said).toEqual(['한미반도체가', '심텍이', 'ISC가', 'HMM이', 'NAVER가', 'S-Oil이', 'KT&G가', '삼성E&A가']);
});

const node = (id: string, kind: GraphNode['kind'], t: number | null = null): GraphNode =>
  ({ id, kind, name: id, symbol: null, change_pct: null, t, link: '' });
const edge = (kind: GraphEdge['kind'], from: string, to: string, label: string, verified = true): GraphEdge =>
  ({ id: `${from}>${to}:${label}`, from, to, kind, label, source: '', link: '', checked: '', since: '', verified });
const graph: Graph = {
  center: '하이닉스', at: 0, note: '', folded: [],
  nodes: [
    node('하이닉스', 'stock'), node('한미', 'stock'), node('와이씨', 'stock'), node('원익', 'stock'),
    node('HBM', 'theme'), node('기사', 'event', kstEpoch('2026-12-24', '09:25')), node('옛 공시', 'event'), node('남의 공시', 'event'),
  ],
  edges: [
    edge('supplies', '한미', '하이닉스', '본더'), edge('supplies', '한미', '하이닉스', '비전 장비'), edge('theme', '한미', 'HBM', '본더 회사'),
    edge('supplies', '원익', '하이닉스', '증착 장비', false), edge('theme', '원익', 'HBM', '장비'),
    edge('theme', '와이씨', 'HBM', '테스터'), edge('theme', '하이닉스', 'HBM', 'HBM 생산'),
    edge('event', '기사', '하이닉스', '뉴스', false), edge('event', '옛 공시', '하이닉스', '공시'), edge('event', '남의 공시', '한미', '공시'),
  ],
};

it('점의 둘째 줄은 가운데 종목과 이어진 까닭이다. 납품이 있으면 테마는 적지 않는다', () => {
  const parts = partsOf(graph);
  expect(graph.nodes.map((n) => noteOf(parts, n)))
    .toEqual(['', '본더, 비전 장비', '테스터', '증착 장비', 'HBM 생산', '뉴스 09:25', '공시', '한미 공시']);
});

it('납품이 확인되지 않았으면 테마가 확인됐어도 확인 안 된 관계다', () => {
  const parts = partsOf(graph);
  expect(graph.nodes.filter((n) => unchecked(parts, n)).map((n) => n.id)).toEqual(['원익', '기사']);
});

it('기록은 횟수만 말한다', () => {
  const history: EdgeHistory = {
    from: { symbol: '000660', name: 'SK하이닉스', market: 'KOSPI' }, to: { symbol: '222800', name: '심텍', market: 'KOSDAQ' },
    rule: { leader_pct: 3, follow_pct: 1.5, within_min: 30 }, days: 22, events: 14, followed: 9, median_delay_s: 300, rows: [], left_out: '', note: '',
  };
  expect(recordLine(history))
    .toBe('최근 22거래일 동안 SK하이닉스가 장중에 한 번이라도 전날보다 3% 이상 오른 날 14번 가운데 9번, 심텍이 30분 안에 1.5% 이상 더 올랐어요.');
  expect(recordLine({ ...history, followed: 0 })).toMatch(/14번 가운데 심텍이 30분 안에 1.5% 이상 더 오른 날은 없어요.$/);
  expect(recordLine({ ...history, events: 0, followed: 0 })).toContain('셀 수 있는 날이 없어요');
});
