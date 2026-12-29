import { describe, expect, it } from 'vitest';
import type { BarTuple, Drawings, Timeframe } from '../api/types';
import { kstEpoch } from '../format';
import { makeFrame, type Frame } from './frame';
import { buildModel } from './model';
import { closeColor, paintNotes } from './paintNotes';
import type { Pen } from './pen';
import { yOf } from './scale';
import { latestView, xOf } from './viewport';

const open = kstEpoch('2026-12-24', '09:00');
const LEGEND = 38;

interface Drawn {
  text?: string;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}

type Over = Partial<Pick<Parameters<typeof makeFrame>[0], 'kind' | 'width' | 'height' | 'legendH' | 'legendW' | 'manual'>>
  & { prevClose?: number; extremes?: boolean; bars?: BarTuple[]; tf?: Timeframe };
/** highs 는 봉마다의 고가, marks 는 이름마다 참인 봉의 번호 */
function frameOf(highs: number[], marks: Record<string, number[]>, over: Over, pen: Partial<Pen> = {}): Frame {
  const { tf = '1m', bars = highs.map((high, i): BarTuple => [open + i * 60, 1_000, high, 990, 1_000, 10, 10_000]) } = over;
  const colors = ['green', 'orange', 'purple'];
  const drawings: Drawings = {
    interval: 1, plots: [], hlines: [], highlights: [],
    marks: Object.entries(marks).map(([name, at], i) => ({ id: name, name, color: colors[i]!, symbol: 'A', line: 1, times: at.map((k) => bars[k]![0]) })),
  };
  const model = buildModel({ symbol: 'A', tf, bars, prevClose: over.prevClose ?? null, drawings });
  const { width = 900 } = over;
  return makeFrame({
    pen: pen as Pen, model, kind: 'candle', compact: false, view: latestView(width - 66, bars.length),
    width, height: 600, left: 0, axisW: 66, axisH: 24, legendH: LEGEND, legendW: 200, manual: null, ...over,
  });
}
/** 표시를 그려 보고 점과 이름이 차지한 자리를 돌려준다. */
function draw(highs: number[], marks: Record<string, number[]>, over: Over = {}): Drawn[] {
  const out: Drawn[] = [];
  const pen = {
    theme: { colors: {} },
    measure: (text: string) => text.length * 11,
    dot: (x: number, y: number, r: number) => out.push({ x0: x - r, x1: x + r, y0: y - r, y1: y + r }),
    text: (text: string, x: number, y: number, look: { align?: string }) => {
      const x0 = x - text.length * (look.align === 'right' ? 11 : 5.5);
      out.push({ text, x0, x1: x0 + text.length * 11, y0: y - 5.5, y1: y + 5.5 });
    },
  };
  paintNotes(frameOf(highs, marks, over, pen as unknown as Pen));
  return out.filter((d) => over.extremes || !d.text?.startsWith('최')); // 최고가와 최저가는 자리가 있을 때만 적는다
}
const hit = (a: Drawn, b: Drawn) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
/** 이름을 덮은 점이나 다른 이름 */
const covered = (drawn: Drawn[]) => drawn.filter((d) => d.text).flatMap((name) => drawn.filter((d) => d !== name && hit(name, d)).map((d) => [name.text, d.text ?? '점']));

describe('같은 때의 신호와 알림', () => {
  const flat = Array.from({ length: 60 }, () => 1_010);

  it('같은 봉이면 이름을 위아래로 따로 적는다', () => {
    const drawn = draw(flat, { '매수 신호': [30], '거래량 알림': [30] });
    expect(drawn.map((d) => d.text).filter(Boolean)).toEqual(['매수 신호', '거래량 알림']);
    expect(covered(drawn)).toEqual([]);
  });

  it.each([1, 2, 3, 5])('%d봉 떨어져 있고 뒤의 봉이 더 높아도 점이 앞의 이름을 덮지 않는다', (apart) => {
    for (let high = 1_010; high <= 1_030; high++) {
      const highs = flat.with(30 + apart, high);
      expect([high, covered(draw(highs, { '매수 신호': [30], '거래량 알림': [30 + apart] }))]).toEqual([high, []]);
    }
  });

  it('가장 높은 봉에 셋이 겹쳐도 이름이 범례 위로 올라가지 않는다', () => {
    const drawn = draw(flat.with(30, 1_100), { 하나: [30], 둘: [30], 셋: [30] });
    expect(drawn.filter((d) => d.text)).toHaveLength(3);
    expect(Math.min(...drawn.map((d) => d.y0))).toBeGreaterThanOrEqual(LEGEND);
  });
});

describe('낮고 좁은 차트의 글자', () => {
  const small = { width: 340, height: 220, legendH: 90, legendW: 230, extremes: true };
  const legend: Drawn = { x0: 0, x1: 10 + 230, y0: 0, y1: 8 + 90 };
  const flat = Array.from({ length: 60 }, () => 1_010);

  it('최고, 전일 종가, 신호의 이름이 범례 밑으로 들어가지도 서로 겹치지도 않는다', () => {
    for (let at = 20; at < 60; at++) {
      const highs = flat.with(at, 1_060);
      for (const prevClose of [985, 1_000, 1_030, 1_060]) {
        const drawn = draw(highs, { '매수 신호': [at] }, { ...small, prevClose });
        expect([at, prevClose, drawn.filter((d) => d.text && hit(d, legend)).map((d) => d.text)]).toEqual([at, prevClose, []]);
        expect([at, prevClose, covered(drawn)]).toEqual([at, prevClose, []]);
      }
    }
  });
  it('앞의 종가의 이름이 그 가까이에서 시작한 마지막 봉을 덮지 않는다', () => {
    // 스무 주 동안 1,100 까지 오르고, 이번 주는 지난주의 종가에서 시작해 위아래로 움직였다
    const weeks = Array.from({ length: 21 }, (_, i): BarTuple => {
      const close = 1_000 + Math.min(i, 19) * 5;
      return [open + i * 7 * 86_400, close - 5, close + 6, close - 11, close, 10, 10_000];
    });
    const name = draw([], {}, { tf: '1w', bars: weeks }).find((d) => d.text === '지난주 종가')!;
    const width = 900 - 66;
    const view = latestView(width, weeks.length);
    expect(name.x1).toBeLessThan(xOf(view, width, 19.5)); // 마지막 봉의 왼쪽 끝
    expect(name.x0).toBeGreaterThan(0);
  });
  it('앞의 종가의 이름은 선의 위와 아래 가운데 오른쪽 끝에 가까운 곳에 적는다', () => {
    // 선의 위쪽은 앞의 스무 봉 자리만 비어 있고, 아래쪽은 모두 비어 있다
    const bars = Array.from({ length: 60 }, (_, i): BarTuple => [open + i * 60, 1_050, 1_060, i < 20 ? 1_040 : 1_000, 1_050, 10, 10_000]);
    const name = draw([], {}, { bars, prevClose: 1_000 }).find((d) => d.text === '전일 종가')!;
    expect(name.x1).toBe(900 - 66 - 8);
  });
  it('선으로 그리면 앞의 종가의 이름이 봉과 봉을 잇는 선도 피한다', () => {
    const zigzag = (a: number, b: number) => Array.from({ length: 60 }, (_, i): BarTuple => [open + i * 60, 0, 0, 0, i % 2 ? a : b, 10, 10_000]);
    /** 이름이 기준선에서 떨어진 쪽. 양수면 아래다 */
    const side = (bars: BarTuple[]) => {
      const over: Over = { bars, prevClose: 1_000, kind: 'line' };
      const name = draw([], {}, over).find((d) => d.text === '전일 종가')!;
      expect(name.x1).toBe(900 - 66 - 8);
      return Math.sign((name.y0 + name.y1) / 2 - yOf(frameOf([], {}, over).boxes[0]!, 1_000));
    };
    expect(side(zigzag(1_000, 1_020))).toBe(1); // 바로 위를 선이 모두 지나간다
    expect(side(zigzag(1_000, 980))).toBe(-1);
  });
  it('자리가 있으면 최고를 적고, 전일 종가는 모든 봉이 그 선에 걸쳐 있어도 적는다', () => {
    const names = draw(flat.with(50, 1_060), {}, { extremes: true, prevClose: 1_000 }).map((d) => d.text);
    expect(names).toEqual(expect.arrayContaining(['최고 1,060', '전일 종가']));
  });
});

it('지금 가격의 색은 앞의 종가와 견주고, 견줄 것이 없으면 첫 봉의 시가와 견준다', () => {
  const week = (day: string, o: number, c: number): BarTuple => [kstEpoch(day, '09:00'), o, Math.max(o, c), Math.min(o, c), c, 1, 1];
  const color = (bars: BarTuple[]) =>
    closeColor({ model: buildModel({ symbol: 'A', tf: '1y', bars }), pen: { theme: { up: '오름', down: '내림', flat: '그대로' } } } as unknown as Frame);
  expect(color([week('2026-01-01', 100, 90)])).toBe('내림'); // 봉이 하나면 그 봉의 색이다
  expect(color([week('2025-01-01', 100, 80), week('2026-01-01', 100, 90)])).toBe('오름');
});
