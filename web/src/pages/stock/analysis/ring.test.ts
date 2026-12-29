import { describe, expect, it } from 'vitest';
import type { Graph, GraphEdge, GraphNode } from '../../../api/types';
import { partsOf } from './parts';
import { centerLabel, orbitOf, radiusOf, wordRadius } from './ring';

const node = (id: string): GraphNode => ({ id, kind: 'stock', name: id, symbol: id, change_pct: null, t: null, link: '' });
const edge = (from: string, to: string): GraphEdge =>
  ({ id: `${from}>${to}`, from, to, kind: 'supplies', label: '', source: '', link: '', checked: '', since: '', verified: true });
const contract = (from: string, to: string) => ({ from, to, content: '', link: '', since: '' });
const score = (from: string, to: string, value: number | null) => ({ from, to, score: value, hit_days: null, miss_days: null });

/** 가운데에 납품하는 회사 셋(가, 나, 다)과 납품받는 회사 하나(라) */
const graph: Graph = {
  center: '가운데', at: 0, note: '', folded: [],
  nodes: ['가운데', '가', '나', '다', '라'].map(node),
  edges: [edge('가', '가운데'), edge('나', '가운데'), edge('다', '가운데'), edge('가운데', '라')],
  keywords: [
    { name: '장비', contracts: [contract('가', '가운데'), contract('다', '가운데')] },
    { name: '혼자', contracts: [contract('나', '가운데')] },
  ],
  moves: { started_on: '2026-12-01', window_days: 120, threshold: 0.3, pairs: [score('가', '가운데', 0.5), score('나', '가운데', -0.2), score('다', '가운데', null)] },
};
const drawn = orbitOf(partsOf(graph), 1000, 640);
const at = (id: string) => drawn.partners.find((p) => p.node.id === id)!;

describe('둥글게 놓기', () => {
  it('납품하는 회사는 왼쪽, 납품받는 회사는 오른쪽에 놓는다', () => {
    expect(drawn.center).toEqual({ x: 500, y: 320, r: 62 });
    for (const id of ['가', '나', '다']) expect(at(id).x).toBeLessThan(500);
    expect(at('라').x).toBeGreaterThan(500);
    expect(at('가').sells).toBe(true);
    expect(at('라').sells).toBe(false);
  });

  it('등락이 비슷할수록 동그라미가 크고, 모르는 회사는 한 가지 크기다', () => {
    expect(radiusOf(0.5)).toBe(33);
    expect(radiusOf(-0.2)).toBe(9);
    expect(radiusOf(null)).toBe(20);
    expect(at('가').r).toBe(33);
    expect([at('다').score, at('라').score]).toEqual([null, null]);
  });

  it('키워드는 회사 하나의 것도 모두 작은 원으로 놓고, 같은 키워드의 회사를 붙여 놓는다', () => {
    const words = Object.fromEntries(drawn.words.map((w) => [w.name, w.of.map((p) => p.node.id)]));
    expect(words).toEqual({ 장비: ['가', '다'], 혼자: ['나'] });
    const order = drawn.partners.filter((p) => p.sells).toSorted((a, b) => a.t - b.t).map((p) => p.node.id);
    expect(Math.abs(order.indexOf('가') - order.indexOf('다'))).toBe(1);
  });

  it('계약이 많은 키워드일수록 원이 조금 크다', () => {
    expect([wordRadius(1), wordRadius(2), wordRadius(9)]).toEqual([6, 7, 10]);
    expect(drawn.words.find((w) => w.name === '장비')!.r).toBe(7);
  });

  it('화살표의 끝은 사는 회사를 가리킨다', () => {
    const tip = (id: string) => drawn.arrows.find((a) => a.id === id)!.head.split(' ')[0]!.split(',').map(Number) as [number, number];
    const far = (point: [number, number], spot: { x: number; y: number }) => Math.hypot(point[0] - spot.x, point[1] - spot.y);
    expect(far(tip('가>가운데'), drawn.center)).toBeCloseTo(drawn.center.r + 3);
    expect(far(tip('가운데>라'), at('라'))).toBeCloseTo(at('라').r + 3);
  });

  it('좁은 자리에서도 키워드의 원이 동그라미를 덮지 않고 그림 안에 있다', () => {
    const narrow = orbitOf(partsOf(graph), 500, 520);
    for (const w of narrow.words) {
      for (const p of narrow.partners) expect(Math.hypot(w.x - p.x, w.y - p.y), `${w.name} / ${p.node.id}`).toBeGreaterThan(w.r + p.r);
      expect(w.x - w.r).toBeGreaterThanOrEqual(0);
      expect(w.x + w.r).toBeLessThanOrEqual(500);
      expect([w.x % 1, w.y % 1]).toEqual([0, 0]);
    }
  });
});

describe('가운데 원 안의 이름', () => {
  it('짧은 이름은 한 줄로 적는다', () => {
    expect(centerLabel('SK하이닉스', 62).font).toBe(14);
    const small = centerLabel('SK하이닉스', 36);
    expect(5.24 * small.font).toBeLessThanOrEqual(small.side);
  });
  it('긴 이름은 원 안에 다 들어가도록 글자를 줄인다', () => {
    const name = 'LIG디펜스앤에어로스페이스';
    for (const r of [36, 48, 62]) {
      const { side, font } = centerLabel(name, r);
      expect(side).toBeLessThan(r * 2);
      const lines = Math.ceil((11.5 * font) / side); // 한글 10자와 영문 3자
      expect(lines * Math.ceil(font * 1.25)).toBeLessThanOrEqual(side);
    }
  });
});
