import { describe, expect, it } from 'vitest';
import { place } from '../../ui/desk/layout';
import { planFor } from '../../ui/desk/plans';
import { TRADE } from './desk';

/** 판을 이 크기로 폈을 때 앞에 보이는 패널마다의 [x, y, 너비, 높이] */
function first(width: number, room: number) {
  const { name, first: arrangement, rules } = planFor(TRADE.plans, width);
  const { height, seats } = place(arrangement, { rules, width, room });
  const boxes = seats.map(({ group, body: { x, y, w, h } }) => [group.shown, [x, y, w, h]]);
  return { name, height, ...Object.fromEntries(boxes) };
}

describe('처음 배치', () => {
  it('넓은 창에서는 세 칸이 창을 채운다', () => {
    expect(first(1_152, 868)).toEqual({
      name: 'wide', height: 868,
      chart: [0, 0, 592, 560], book: [600, 0, 248, 560], order: [856, 0, 296, 560],
      trades: [0, 568, 592, 300], talk: [600, 568, 248, 300], news: [856, 568, 296, 300],
    });
  });
  it('창이 낮으면 호가 스무 줄이 들어가는 높이를 지키고 내려 본다', () => {
    expect(first(1_065, 668)).toMatchObject({ name: 'wide', height: 844, chart: [0, 0, 505, 536], book: [513, 0, 248, 536] });
  });
  it('작은 노트북에서는 차트 옆에 호가, 주문, 체결 가운데 하나만 보인다', () => {
    expect(first(913, 668)).toEqual({
      name: 'mid', height: 892,
      chart: [0, 0, 565, 584], order: [573, 48, 340, 536], talk: [0, 592, 565, 300], news: [573, 592, 340, 300],
    });
  });
  it('좁은 창에서는 차트 아래에 호가와 주문이 나란히 놓인다', () => {
    expect(first(790, 653)).toEqual({
      name: 'small', height: 1_680,
      chart: [0, 0, 790, 380], book: [0, 388, 391, 636], order: [399, 388, 391, 636],
      talk: [0, 1_032, 391, 340], news: [399, 1_032, 391, 340], trades: [0, 1_380, 790, 300],
    });
  });
  it('휴대전화에서는 모든 패널에 높이가 정해져 있다', () => {
    const phone = planFor(TRADE.plans, 374);
    expect(phone.name).toBe('phone');
    expect(Object.keys(phone.flow!).sort()).toEqual(Object.keys(TRADE.panels).sort());
  });
});
