import { describe, expect, it } from 'vitest';
import { place } from '../../ui/desk/layout';
import { planFor } from '../../ui/desk/plans';
import { DEBUG } from './desk';

/** 판을 이 크기로 폈을 때 패널마다의 [x, y, 너비, 높이] */
function first(width: number, room: number) {
  const { name, first: arrangement, rules } = planFor(DEBUG.plans, width);
  const { height, seats } = place(arrangement, { rules, width, room });
  return { name, height, ...Object.fromEntries(seats.map(({ group, body: { x, y, w, h } }) => [group.shown, [x, y, w, h]])) };
}

describe('디버거의 배치', () => {
  it('넓으면 한 화면에 다 들어가고 차트가 남는 너비를 채운다', () => {
    expect(first(1_440, 836)).toEqual({
      name: 'wide', height: 836,
      charts: [0, 0, 536, 836], lights: [544, 0, 340, 616], book: [892, 0, 248, 616], ticks: [1_148, 0, 292, 616],
      more: [544, 624, 896, 212],
    });
  });
  it('창이 낮으면 호가가 다 들어가는 높이를 지키고 내려 본다', () => {
    expect(first(1_440, 500)).toMatchObject({ height: 640, book: [892, 0, 248, 420], more: [544, 428, 896, 212] });
  });
  it('옆 패널을 펼친 노트북에서는 차트 옆에 조건만 둔다', () => {
    expect(first(1_137, 700)).toMatchObject({
      name: 'mid', height: 1_336, charts: [0, 0, 789, 600], lights: [797, 0, 340, 600], more: [0, 1_036, 1_137, 300],
    });
  });
  it('좁은 창에서는 차트 아래로 차례로 쌓인다', () => {
    expect(first(790, 560)).toEqual({
      name: 'small', height: 1_744,
      charts: [0, 0, 790, 600], lights: [0, 608, 790, 400], book: [0, 1_016, 391, 420], ticks: [399, 1_016, 391, 420],
      more: [0, 1_444, 790, 300],
    });
  });
});
