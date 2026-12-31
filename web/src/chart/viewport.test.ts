import { describe, expect, it } from 'vitest';
import type { BarTuple } from '../api/types';
import { atLatest, carryView, clampView, indexAt, latestView, panBy, reveal, sinceView, startsOver, visibleRange, xOf, zoomAt, type Scene, widthSince } from './viewport';

const WIDTH = 1_000;
const bars = (count: number, from = 0): BarTuple[] => Array.from({ length: count }, (_, i) => [(from + i) * 60, 1, 1, 1, 1, 1, 1]);

describe('마지막 봉을 보여 주는 구간', () => {
  it.each([0, 1, 2, 3, 50, 20_000])('봉이 %d개여도 마지막 봉이 화면 안에 있다', (count) => {
    const v = latestView(WIDTH, count);
    expect(Number.isFinite(v.right) && Number.isFinite(v.barW)).toBe(true);
    const { from, to } = visibleRange(v, WIDTH, count);
    if (!count) expect(from).toBeGreaterThan(to);
    else {
      expect(to).toBe(count - 1);
      const x = xOf(v, WIDTH, count - 1);
      expect(x).toBeGreaterThan(WIDTH * 0.8);
      expect(x + v.barW / 2).toBeLessThan(WIDTH);
    }
  });

  it('봉이 몇 개뿐이면 굵게, 많으면 알맞게 그린다', () => {
    expect(latestView(WIDTH, 2).barW).toBe(40);
    expect(latestView(WIDTH, 20_000).barW).toBeCloseTo(1_000 / 130, 9);
    expect(latestView(220, 20_000).barW).toBe(4); // 좁은 차트에서도 4px 보다 가늘지 않다
  });
});

describe('봉과 위치', () => {
  it('번호로 같은 간격에 놓고 서로 되돌릴 수 있다', () => {
    const v = { right: 100, barW: 8 };
    expect(xOf(v, WIDTH, 100)).toBe(WIDTH);
    expect(xOf(v, WIDTH, 99)).toBe(WIDTH - 8);
    expect(indexAt(v, WIDTH, xOf(v, WIDTH, 42))).toBe(42);
  });
  it('반쯤 잘린 봉도 보이는 봉이다', () => {
    expect(visibleRange({ right: 9.4, barW: 100 }, WIDTH, 50)).toEqual({ from: 0, to: 9 });
    expect(visibleRange({ right: 9.6, barW: 100 }, WIDTH, 50)).toEqual({ from: 0, to: 10 });
    expect(visibleRange({ right: 30.6, barW: 100 }, WIDTH, 50)).toEqual({ from: 21, to: 31 });
  });
});

describe('확대', () => {
  const start = { right: 5_000, barW: 8 };
  it.each([1.5, 0.7, 3])('%d배로 해도 포인터 아래의 봉은 그 자리에 있다', (factor) => {
    const before = indexAt(start, WIDTH, 300);
    const after = zoomAt(start, WIDTH, 20_000, 300, factor);
    expect(after.barW).toBeCloseTo(8 * factor, 9);
    expect(indexAt(after, WIDTH, 300)).toBeCloseTo(before, 6);
  });
  it('끝없이 확대하거나 줄이지 않는다', () => {
    expect(zoomAt(start, WIDTH, 20_000, 300, 1e6).barW).toBe(48);
    const far = zoomAt(start, WIDTH, 20_000, 300, 1e-9);
    expect(far.barW).toBe(0.1);
    expect(zoomAt({ right: 200, barW: 8 }, WIDTH, 200, 300, 1e-9).barW).toBe(2.5); // 봉 200개가 화면의 절반을 채울 때까지만
  });
  it('마지막 봉을 보며 줄일 때 오른쪽이 더 비지 않는다', () => {
    const v = latestView(WIDTH, 20_000);
    const empty = (view: typeof v) => WIDTH - xOf(view, WIDTH, 19_999);
    const out = zoomAt(v, WIDTH, 20_000, 100, 0.25);
    expect(empty(out)).toBeLessThanOrEqual(empty(v) + 1e-6);
  });
  it.each([0, 1, 2])('봉이 %d개일 때도 숫자가 깨지지 않는다', (count) => {
    let v = latestView(WIDTH, count);
    for (const factor of [2, 0.1, 10, 0.5]) v = zoomAt(v, WIDTH, count, 500, factor);
    v = panBy(v, WIDTH, count, 5_000);
    expect(Number.isFinite(v.right) && v.barW > 0).toBe(true);
    if (count) expect(visibleRange(v, WIDTH, count).to).toBeGreaterThanOrEqual(0);
  });
});

describe('정한 봉부터 끝까지 보여 주는 구간', () => {
  it.each([[700, 381], [700, 30], [381, 381], [5_000, 381]])('봉 %d개 가운데 마지막 %d개가 모두 보인다', (count, shown) => {
    for (const width of [290, WIDTH]) {
      const v = sinceView(width, count, count - shown);
      expect(clampView(v, width, count)).toEqual(v);
      const { from, to } = visibleRange(v, width, count);
      expect(to).toBe(count - 1);
      expect(xOf(v, width, count - shown) - v.barW / 2).toBeGreaterThanOrEqual(0);
      expect(count - from - shown).toBeLessThan(shown * 0.1); // 그 앞의 봉이 자리를 많이 차지하지 않는다
    }
  });
  it('정한 봉이 아직 없으면 마지막 봉을 보여 준다', () => {
    for (const count of [0, 5]) expect(sinceView(WIDTH, count, count)).toEqual(latestView(WIDTH, count));
  });
});

describe('처음부터 다시 맞출 때', () => {
  const OPEN = 1_000;
  const running: Scene = { symbol: '042700', tf: '1m', since: null, paused: false };
  const over: Scene = { ...running, since: OPEN };
  const picked: Scene = { ...running, paused: true };
  it('종목이나 간격이 바뀌면 옮겨 놓았어도 다시 맞춘다', () => {
    expect(startsOver(running, { ...running, symbol: '000660' }, true)).toBe(true);
    expect(startsOver(over, { ...over, tf: '5m' }, true)).toBe(true);
    expect(startsOver(running, running, false)).toBe(false);
  });
  it('보던 재생이 끝나면 하루를 모두 보여 주되, 사용자가 옮겨 놓은 차트는 그대로 둔다', () => {
    expect(startsOver(running, over, false)).toBe(true);
    expect(startsOver(running, over, true)).toBe(false);
  });
  it('하루 전체 보기를 누르거나 끝난 재생을 되감으면 옮겨 놓았어도 다시 맞춘다', () => {
    expect(startsOver(picked, over, true)).toBe(true);
    expect(startsOver(over, picked, true)).toBe(true);
    expect(startsOver(over, running, true)).toBe(true);
  });
});

describe('끌기', () => {
  it('오른쪽으로 끌면 옛 봉이 나온다', () => expect(panBy({ right: 5_000, barW: 8 }, WIDTH, 20_000, 80).right).toBe(4_990));
  it('어느 쪽으로 끌어도 봉이 화면 절반은 남는다', () => {
    const count = 20_000;
    const v = { right: 5_000, barW: 8 };
    const oldest = panBy(v, WIDTH, count, 1e9);
    expect(xOf(oldest, WIDTH, 0)).toBeCloseTo(WIDTH / 2, 6);
    const newest = panBy(v, WIDTH, count, -1e9);
    expect(xOf(newest, WIDTH, count - 1)).toBeCloseTo(WIDTH / 2, 6);
  });
});

describe('봉이 바뀔 때', () => {
  it('마지막 봉을 보고 있으면 새 봉을 따라간다', () => {
    const v = latestView(WIDTH, 300);
    const next = carryView(v, WIDTH, bars(300), bars(301));
    expect(next.right).toBe(v.right + 1);
    expect(atLatest(next, 301)).toBe(true);
  });
  it('옛 봉을 보고 있으면 새 봉이 생겨도, 앞에 옛 봉이 붙어도 보던 봉이 그 자리에 있다', () => {
    const v = { right: 150.4, barW: 8 };
    expect(carryView(v, WIDTH, bars(300), bars(301))).toEqual(v);
    const older = [...bars(200, -200), ...bars(300)];
    const moved = carryView(v, WIDTH, bars(300), older);
    expect(xOf(moved, WIDTH, 200 + 100)).toBeCloseTo(xOf(v, WIDTH, 100), 9);
  });
  it('봉이 없다가 생기면 마지막 봉으로 간다', () => expect(carryView({ right: 0, barW: 8 }, WIDTH, [], bars(5))).toEqual(latestView(WIDTH, 5)));
  it('봉이 줄어도 화면 밖을 보지 않는다', () => {
    const v = carryView({ right: 299, barW: 8 }, WIDTH, bars(300), bars(3));
    expect(visibleRange(v, WIDTH, 3).to).toBe(2);
  });
});

describe('봉이 보이게 옮기기', () => {
  const v = { right: 1_000, barW: 10 };
  it('이미 보이면 그대로 둔다', () => expect(reveal(v, WIDTH, 5_000, 950)).toBe(v));
  it('밖에 있으면 가까운 쪽 끝이나 정한 자리에 둔다', () => {
    expect(xOf(reveal(v, WIDTH, 5_000, 800), WIDTH, 800)).toBeCloseTo(30, 6);
    expect(xOf(reveal(v, WIDTH, 5_000, 1_200), WIDTH, 1_200)).toBeCloseTo(970, 6);
    expect(xOf(reveal(v, WIDTH, 5_000, 3_000, 0.7), WIDTH, 3_000)).toBeCloseTo(700, 6);
  });
  it('막는 범위 안에서만 움직인다', () => {
    const near = reveal({ right: 200, barW: 8 }, WIDTH, 201, 0);
    expect(near).toEqual(clampView(near, WIDTH, 201));
  });
});

describe('줄이는 한도', () => {
  it('least 를 주면 봉을 그보다 좁게 줄이지 못한다', () => {
    expect(clampView({ right: 100, barW: 0.5 }, 600, 2_000, 3).barW).toBe(3);
    expect(zoomAt({ right: 100, barW: 4 }, 600, 2_000, 300, 0.01, 3).barW).toBe(3);
  });
  it('주지 않으면 전처럼 더 줄일 수 있다', () => expect(clampView({ right: 100, barW: 0.5 }, 600, 2_000).barW).toBeLessThan(3));
  it('since 부터 끝까지가 한 화면에 드는 너비를 센다', () => expect(widthSince(1_000, 500, 30)).toBeCloseTo(2));
});
