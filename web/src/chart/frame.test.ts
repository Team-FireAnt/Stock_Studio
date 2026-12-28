import { describe, expect, it } from 'vitest';
import type { BarTuple, Drawings, Order, Side } from '../api/types';
import { kstEpoch } from '../format';
import { boxAt, gatherDeals, layoutPanes, makeFrame, priceRange, type Frame } from './frame';
import { buildModel, type Deal, type ModelInput } from './model';
import { bodyWidth } from './paintBars';
import type { Pen } from './pen';
import { yOf } from './scale';
import { newStudy } from './studies';
import { latestView } from './viewport';

const open = kstEpoch('2026-12-24', '09:00');
const flat = (count: number, price = 165_000) =>
  Array.from({ length: count }, (_, i): BarTuple => [open + i * 60, price, price, price, price, 100, price * 100]);
const model = (over: Partial<ModelInput> = {}) => buildModel({ symbol: 'A', tf: '1m', bars: flat(100), prevClose: null, ...over });

const WIDTH = 900;
/** 자리 계산에는 붓을 쓰지 않는다 */
const frame = (m: ReturnType<typeof model>, over: Partial<Parameters<typeof makeFrame>[0]> = {}): Frame =>
  makeFrame({
    pen: {} as Pen, model: m, kind: 'candle', compact: false, view: latestView(WIDTH - 66, m.bars.length),
    width: WIDTH, height: 600, left: 0, axisW: 66, axisH: 24, legendH: 38, legendW: 200, manual: null, ...over,
  });

describe('칸의 높이', () => {
  it.each([1, 2, 3, 4, 6])('칸이 %d개여도 빈틈없이 나누고 가격 칸이 가장 크다', (count) => {
    const panes = layoutPanes(count, 600, false);
    expect(panes[0]!.y0).toBe(0);
    expect(panes.at(-1)!.y1).toBe(600);
    for (let i = 1; i < count; i++) expect(panes[i]!.y0).toBe(panes[i - 1]!.y1);
    const heights = panes.map((p) => p.y1 - p.y0);
    expect(heights[0]).toBe(Math.max(...heights));
    expect(heights[0]).toBeGreaterThanOrEqual(600 * 0.45 - 1);
  });
});

describe('가격 범위', () => {
  it('봉이 하나도 없으면 범위도 없다', () => expect(priceRange(model({ bars: [] }), 'candle', 0, -1)).toBeNull());

  it('가격이 모두 같아도 여덟 호가만큼 벌린다', () => {
    expect(priceRange(model(), 'candle', 0, 99)).toEqual({ min: 165_000 - 400, max: 165_000 + 400 });
    const f = frame(model());
    expect(yOf(f.boxes[0]!, 165_000)).toBeCloseTo((f.boxes[0]!.top + f.boxes[0]!.bottom) / 2, 6);
  });

  it('선으로 그릴 때는 종가만 본다', () => {
    const bars: BarTuple[] = [[open, 100_000, 120_000, 90_000, 110_000, 1, 1], [open + 60, 110_000, 112_000, 101_000, 100_000, 1, 1]];
    expect(priceRange(model({ bars }), 'candle', 0, 1)).toEqual({ min: 90_000, max: 120_000 });
    expect(priceRange(model({ bars }), 'line', 0, 1)).toEqual({ min: 100_000, max: 110_000 });
  });

  it('전일 종가는 가까울 때만 담고, 멀리 있는 지표 때문에 봉이 납작해지지 않는다', () => {
    expect(priceRange(model({ prevClose: 164_500 }), 'candle', 0, 99)).toEqual({ min: 164_500, max: 165_400 });
    expect(priceRange(model({ prevClose: 120_000 }), 'candle', 0, 99)).toEqual({ min: 164_600, max: 165_400 });
    const jumped = [...flat(20, 100_000), ...flat(20, 165_000).map((b): BarTuple => [b[0] + 1_200, ...b.slice(1)] as BarTuple)];
    const range = priceRange(model({ bars: jumped, studies: [newStudy('sma', { length: 20 })] }), 'candle', 30, 39)!;
    expect(range).toEqual({ min: 164_600 - 400, max: 165_400 });
  });
});

describe('그림의 자리', () => {
  it.each([0, 1, 2])('봉이 %d개여도 모든 자리가 숫자다', (count) => {
    const f = frame(model({ bars: flat(count), studies: [newStudy('volume'), newStudy('rsi'), newStudy('macd'), newStudy('bollinger')] }));
    for (const box of f.boxes) {
      expect([box.min, box.max, box.top, box.bottom].every(Number.isFinite)).toBe(true);
      expect(box.max).toBeGreaterThan(box.min);
      expect(box.bottom).toBeGreaterThan(box.top);
    }
    expect(f.boxes[0]!.blank).toBe(count === 0);
  });

  it('보이는 값이 없는 칸은 비었다고 적는다', () => {
    const plot: Drawings['plots'][number] = {
      id: 'p', name: '등락률', color: 'teal', pane: 'own', unit: 'ratio', symbol: 'A', line: 1, points: [[open, 0.01]],
    };
    const f = frame(model({ drawings: { interval: 1, plots: [plot], hlines: [], highlights: [], marks: [] }, bars: flat(500) }));
    expect(f.boxes.map((b) => b.blank)).toEqual([false, true]);
  });

  it('거래량은 바닥이 0 이고, 거래가 없어도 칸이 무너지지 않는다', () => {
    const volume = [newStudy('volume')];
    expect(frame(model({ studies: volume })).boxes[1]).toMatchObject({ min: 0, max: 100 });
    const quiet = flat(30).map((b): BarTuple => [b[0], b[1], b[2], b[3], b[4], 0, 0]);
    expect(frame(model({ bars: quiet, studies: volume })).boxes[1]).toMatchObject({ min: 0, max: 1 });
  });

  it('범례가 길어지면 봉이 내려가되 칸의 40% 를 넘지 않는다', () => {
    expect(frame(model(), { legendH: 38 }).boxes[0]!.top).toBe(62);
    expect(frame(model(), { legendH: 9_999 }).boxes[0]!.top).toBeCloseTo(576 * 0.4, 6);
  });

  it('작은 차트에 표시가 있으면 가장 높은 봉에 쌓은 점까지 다 보일 만큼 위를 비운다', () => {
    const mark = (name: string, times: number[]) => ({ id: name, name, color: 'red', symbol: 'A', line: 1, times });
    const topOf = (...marks: Drawings['marks']) =>
      frame(model({ drawings: { interval: 1, plots: [], hlines: [], highlights: [], marks } }), { compact: true, legendH: 0 }).boxes[0]!.top;
    expect(topOf()).toBe(10);
    expect(topOf(mark('돌파', [open]))).toBe(17); // 봉에서 6 띄우고, 반지름 5 인 점에 12 의 자리
    expect(topOf(mark('돌파', [open]), mark('급등', [open]))).toBe(29); // 같은 봉의 점은 12 씩 위로 쌓는다
  });

  it('축을 끌어 정한 범위를 그대로 쓴다', () => expect(frame(model(), { manual: { min: 1, max: 9 } }).boxes[0]).toMatchObject({ min: 1, max: 9 }));

  it('y 가 속한 칸을 찾는다', () => {
    const f = frame(model({ studies: [newStudy('volume')] }));
    expect([0, f.boxes[1]!.y0 - 1, f.boxes[1]!.y0, f.bottom].map((y) => boxAt(f, y))).toEqual([0, 0, 1, -1]);
  });
});

describe('비교 선의 왼쪽 축', () => {
  it('1% 의 높이가 가격 축보다 커지지 않는다', () => {
    const bars = flat(100).map((b, i): BarTuple => [b[0], 100_000, 100_000 + i * 50, 100_000, 100_000 + i * 50, 1, 1]);
    const calm = { name: '코스피', points: bars.map((b, i): [number, number] => [b[0], 0.1 + (i % 2) * 0.1]) };
    const f = frame(model({ bars, prevClose: 100_000, compare: calm }));
    const price = f.boxes[0]!;
    const perPercent = (price.bottom - price.top) / (((price.max - price.min) / 100_000) * 100);
    const own = (f.compare!.bottom - f.compare!.top) / (f.compare!.max - f.compare!.min);
    expect(own).toBeLessThanOrEqual(perPercent + 1e-9);
    const mid = (f.compare!.min + f.compare!.max) / 2;
    expect(mid).toBeCloseTo(0.15, 6);
  });
  it('보이는 구간에 값이 없으면 축도 없다', () => expect(frame(model({ compare: { name: '코스피', points: [] } })).compare).toBeNull());
});

describe('봉의 몸통', () => {
  it.each([1, 2, 3])('화면 배율 %d 에서 봉 사이를 1px 넘게 비우고 심지가 가운데에 온다', (dpr) => {
    for (let barW = 4 / dpr; barW < 48; barW += 0.37) {
      const body = bodyWidth(barW, dpr);
      expect(body).toBeLessThanOrEqual(barW * dpr - 1);
      expect((body - Math.max(1, Math.floor(dpr))) % 2).toBe(0);
    }
    expect(bodyWidth(0.2, dpr)).toBe(dpr);
  });
});

describe('주문 표시 모으기', () => {
  const deal = (index: number, side: Side = 'buy'): Deal => ({ index, side, price: 165_000, orders: [{ id: index } as Order] });
  const deals = [deal(10), deal(50), deal(52), deal(52, 'sell'), deal(53)];
  const gathered = (f: Frame, side: Side) => gatherDeals(f, side).map((d) => [d.deal.index, d.deal.orders.map((o) => o.id)]);

  it('겹칠 만큼 가까우면 새 주문의 표시에 모으고, 떨어져 있거나 방향이 다르면 따로 둔다', () => {
    const f = frame({ ...model(), deals }, { view: { right: 99, barW: 4 } });
    expect(gathered(f, 'buy')).toEqual([[53, [52, 53]], [50, [50]], [10, [10]]]);
    expect(gathered(f, 'sell')).toEqual([[52, [52]]]);
    expect(gathered(f, 'buy')).toEqual(gathered(f, 'buy')); // 여러 번 그려도 모델의 주문은 늘지 않는다
    expect(deals[4]!.orders).toHaveLength(1);
  });
  it('가까이서 보면 모두 따로 보이고, 화면 밖의 주문은 뺀다', () => {
    const f = frame({ ...model(), deals }, { view: { right: 60, barW: 40 } });
    expect(gathered(f, 'buy')).toEqual([[53, [53]], [52, [52]], [50, [50]]]);
  });
});
