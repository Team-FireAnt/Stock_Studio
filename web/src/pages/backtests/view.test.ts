import { describe, expect, it } from 'vitest';
import type { Line } from './curve';
import { DAY_MINUTES } from './curve';
import { fitView, isWhole, MIN_SPAN, panView, spanLike, pinchView, recentView, sameView, valuesIn, wholeView, zoomView } from './view';

const END = 4;

describe('자산 곡선에서 보는 구간', () => {
  it('처음에는 마지막 5일을 보고, 기록이 그보다 짧으면 전체를 본다', () => {
    expect(recentView(22)).toEqual({ from: 17, to: 22 });
    expect(recentView(END)).toEqual(wholeView(END));
  });
  it('확대해도 마우스가 가리킨 자리는 제자리에 있다', () => {
    const view = zoomView(wholeView(END), END, 2, 1);
    expect(view).toEqual({ from: 0.5, to: 2.5 });
    expect((1 - view.from) / (view.to - view.from)).toBe(0.25); // 확대하기 전에도 왼쪽에서 4분의 1 자리였다
  });
  it('끝까지 축소하면 전체를 보고, 그보다 넓어지지 않는다', () => {
    const view = zoomView({ from: 1, to: 2 }, END, 0.01, 1.5);
    expect(view).toEqual(wholeView(END));
    expect(isWhole(view, END)).toBe(true);
  });
  it('30분보다 좁게는 확대하지 않는다', () => {
    const view = zoomView({ from: 1, to: 2 }, END, 1_000, 1.5);
    expect(view.to - view.from).toBeCloseTo(MIN_SPAN);
  });
  it('옆으로 옮겨도 기록 밖으로 나가지 않는다', () => {
    expect(panView({ from: 1, to: 2 }, END, 0.5)).toEqual({ from: 1.5, to: 2.5 });
    expect(panView({ from: 1, to: 2 }, END, 10)).toEqual({ from: 3, to: 4 });
    expect(panView({ from: 1, to: 2 }, END, -10)).toEqual({ from: 0, to: 1 });
  });
  it('끝까지 확대했거나 끝에 닿았으면 더 고쳐도 그대로다', () => {
    const tight = zoomView({ from: 1, to: 2 }, END, 1_000, 1.5);
    expect(sameView(zoomView(tight, END, 2, 1.5), tight)).toBe(true);
    expect(sameView(zoomView(wholeView(END), END, 0.5, 1), wholeView(END))).toBe(true);
    expect(sameView(panView({ from: 3, to: 4 }, END, 1), { from: 3, to: 4 })).toBe(true);
    expect(sameView(zoomView(wholeView(END), END, 2, 1), wholeView(END))).toBe(false);
  });
  it('두 손가락을 벌리면 가운데를 중심으로 확대하고, 손가락을 따라 옮긴다', () => {
    expect(pinchView({ from: 0, to: 4 }, END, 2, 2, 0)).toEqual({ from: 1, to: 3 });
    expect(pinchView({ from: 0, to: 4 }, END, 2, 2, 1)).toEqual({ from: 0.5, to: 2.5 }); // 손가락이 오른쪽으로 가면 앞쪽이 보인다
  });
  it('기록이 30분보다 짧으면 그 전체를 본다', () => {
    expect(fitView({ from: 0, to: 1 }, 0.01)).toEqual({ from: 0, to: 0.01 });
  });
});

describe('구간 안의 값', () => {
  const line: Line = [[0, 0], [1, 10], [2, -4], [3, 2]];
  it('구간 안의 기록과 양끝의 높이를 준다', () => {
    expect(valuesIn(line, { from: 0.5, to: 1.5 })).toEqual([5, 10, 3]);
  });
  it('기록이 하나도 들지 않는 좁은 구간에서도 양끝의 높이가 있다', () => {
    expect(valuesIn(line, { from: 0.2, to: 0.4 })).toEqual([2, 4]);
  });
  it('빈 선에는 값이 없다', () => {
    expect(valuesIn([], { from: 0, to: 1 })).toEqual([]);
  });
});

describe('종목 차트와 맞춘 가장 좁은 폭', () => {
  it('종목 차트를 끝까지 확대했을 때 한 화면에 드는 시간과 같다', () => {
    // 폭 480px 에 48px 짜리 봉이 10개 든다. 30분봉이면 300분이다
    expect(spanLike(480, 30, 48) * DAY_MINUTES).toBeCloseTo(300);
    expect(spanLike(480, 5, 48) * DAY_MINUTES).toBeCloseTo(50);
  });
  it('곡선의 점이 5분마다 있어서 10분보다 좁히지 않는다', () => expect(spanLike(480, 1, 48) * DAY_MINUTES).toBeCloseTo(10));
  it('그 폭보다 더 확대되지 않는다', () => {
    const least = spanLike(480, 30, 48);
    const view = zoomView({ from: 1, to: 2 }, 5, 1_000, 1.5, least);
    expect(view.to - view.from).toBeCloseTo(least);
  });
});
