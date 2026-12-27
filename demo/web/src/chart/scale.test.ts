import { describe, expect, it } from 'vitest';
import { extend, gridValues, niceStep, placeLabels, reach, stretch, tickSize, toTick, valueAt, widen, yOf, type Scale } from './scale';

describe('호가 단위', () => {
  it.each([
    [1, 1], [1_999, 1], [2_000, 5], [4_995, 5], [5_000, 10], [19_990, 10], [20_000, 50], [49_950, 50],
    [50_000, 100], [199_900, 100], [200_000, 500], [499_500, 500], [500_000, 1_000], [1_231_000, 1_000],
  ])('%d원은 %d원씩 움직인다', (price, tick) => expect(tickSize(price)).toBe(tick));

  it('가장 가까운 호가로 맞춘다', () => {
    expect([1_234.4, 4_998, 164_549, 164_551, 250_260].map(toTick)).toEqual([1_234, 5_000, 164_500, 164_600, 250_500]);
  });
});

describe('값과 위치', () => {
  const scale: Scale = { min: 100, max: 200, top: 10, bottom: 210 };
  it('위가 큰 값이고 서로 되돌릴 수 있다', () => {
    expect([yOf(scale, 200), yOf(scale, 150), yOf(scale, 100)]).toEqual([10, 110, 210]);
    for (const v of [80, 133, 240]) expect(valueAt(scale, yOf(scale, v))).toBeCloseTo(v, 9);
  });
});

describe('범위', () => {
  it('값없음은 건너뛰고, 모두 값없음이면 null 이다', () => {
    expect(extend(null, [NaN, 3, NaN, 7, 99], 0, 3)).toEqual({ min: 3, max: 7 });
    expect(extend({ min: 5, max: 6 }, [1, NaN], 0, 1)).toEqual({ min: 1, max: 6 });
    expect(extend(null, [NaN, NaN], 0, 1)).toBeNull();
    expect(extend(null, [], 0, -1)).toBeNull();
  });
  it('좁으면 가운데에서 벌리고, 넉넉하면 그대로 둔다', () => {
    expect(widen({ min: 100, max: 100 }, 8)).toEqual({ min: 96, max: 104 });
    expect(widen({ min: 90, max: 110 }, 8)).toEqual({ min: 90, max: 110 });
  });
  it('가까운 선은 담고 먼 선은 담지 않는다', () => {
    expect(reach({ min: 100, max: 110 }, 113)).toEqual({ min: 100, max: 113 });
    expect(reach({ min: 100, max: 110 }, 90)).toEqual({ min: 100, max: 110 });
  });
  it('가운데를 두고 늘인다', () => expect(stretch({ min: 100, max: 200 }, 2)).toEqual({ min: 50, max: 250 }));
});

describe('눈금', () => {
  it.each([
    [1_000, 5, 0, 200], [1_100, 5, 0, 500], [70, 5, 0, 20], [0.31, 4, 0, 0.1], [10, 10, 100, 100], [3_000, 4, 100, 1_000],
  ])('%d 를 %d칸으로 나누면(최소 %d) %d', (span, count, smallest, step) => expect(niceStep(span, count, smallest)).toBeCloseTo(step, 9));

  it('간격은 언제나 1, 2, 5 로 시작하고 칸 수를 넘지 않는다', () => {
    for (let span = 0.003; span < 1e7; span *= 1.37) {
      const step = niceStep(span, 6);
      expect(['1', '2', '5']).toContain(step.toExponential(3)[0]);
      expect(span / step).toBeLessThanOrEqual(6 + 1e-6);
    }
  });
  it('범위 안의 배수를 끝까지 넣고 -0 은 만들지 않는다', () => {
    expect(gridValues({ min: 164_300, max: 165_000 }, 200)).toEqual([164_400, 164_600, 164_800, 165_000]);
    const around = gridValues({ min: -0.5, max: 1 }, 0.5);
    expect(around).toEqual([-0.5, 0, 0.5, 1]);
    expect(around.some((v) => Object.is(v, -0))).toBe(false);
  });
});

describe('축의 이름표', () => {
  const place = (...ys: number[]) => placeLabels(ys.map((y) => ({ y, height: 18 })));
  it('겹치지 않으면 제자리에 둔다', () => expect(place(100, 200, 50)).toEqual([100, 200, 50]));
  it('겹치면 현재가는 두고 나머지를 위아래로 민다', () => {
    expect(place(100, 105, 96)).toEqual([100, 118, 82]);
    expect(place(100, 100, 101, 119)).toEqual([100, 118, 136, 154]);
  });
  it('높이가 다른 이름표도 닿지 않는다', () => {
    expect(placeLabels([{ y: 100, height: 34 }, { y: 110, height: 18 }])).toEqual([100, 126]);
    expect(placeLabels([])).toEqual([]);
  });
  it('칸의 끝에 걸리면 안으로 들이고, 그래도 서로 겹치지 않는다', () => {
    expect(placeLabels([{ y: 5, height: 34 }], 0, 200)).toEqual([17]);
    expect(placeLabels([{ y: 5, height: 34 }, { y: 12, height: 18 }, { y: 2, height: 18 }], 0, 200)).toEqual([35, 61, 9]);
    expect(placeLabels([{ y: 195, height: 18 }, { y: 190, height: 18 }], 0, 200)).toEqual([191, 173]);
  });
});
