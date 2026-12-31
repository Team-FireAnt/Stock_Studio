import type { Side, Timeframe } from '../api/types';
import { CLOSE, HIGH, LOW } from './bars';
import type { Deal, Model } from './model';
import type { Pen } from './pen';
import { extend, reach, tickSize, widen, type Range, type Scale } from './scale';
import type { Pane } from './studies';
import { visibleRange, xOf, type Viewport } from './viewport';

export type ChartKind = 'candle' | 'line' | 'area';
/** 정말로 그리는 모양. 틱 하나는 가격이 하나뿐이라 캔들로 그리면 점처럼 흩어진다. 그래서 선으로 잇는다 */
export const kindFor = (tf: Timeframe, kind: ChartKind): ChartKind => (tf === 'tick' && kind === 'candle' ? 'line' : kind);

/** 칸 하나의 자리와 눈금. y0~y1 은 칸 전체, top~bottom 은 값이 놓이는 안쪽이다. */
export interface Box extends Scale {
  pane: Pane;
  y0: number;
  y1: number;
  /** 보이는 구간에 값이 하나도 없다. 눈금을 적지 않는다 */
  blank: boolean;
}

/** 글자나 표시, 범례가 차지한 네모. 뒤에 그리는 것이 비켜 간다 */
export interface Taken {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}

/** 한 번 그리는 데 필요한 모든 것. 그리는 함수는 이것을 읽기만 한다. */
export interface Frame {
  pen: Pen;
  model: Model;
  kind: ChartKind;
  /** 사고판 자리를 선 위의 점으로 찍을지. 아니면 봉 옆의 화살표다 */
  dots?: boolean;
  compact: boolean;
  view: Viewport;
  width: number;
  height: number;
  /** 봉을 그리는 곳. 왼쪽에는 비교 축, 오른쪽에는 가격 축, 아래에는 시간 축이 있다 */
  left: number;
  right: number;
  bottom: number;
  boxes: Box[];
  /** 가격 칸의 범례가 덮은 자리 */
  legend: Taken;
  /** 비교 선의 왼쪽 축 */
  compare: Scale | null;
  /** 조금이라도 보이는 봉. 하나도 없으면 from > to */
  from: number;
  to: number;
}

/** 보통 크기의 차트에서 범례가 놓인 곳. 봉을 그리는 곳의 왼쪽 위에서 잰다 */
export const LEGEND_AT = { top: 8, left: 10 };
/** 표시 하나의 높이. 한 봉에 여럿이면 이만큼씩 위로 쌓는다. 이름을 적은 것과 점만 찍은 것 */
export const NAMED = 28;
export const DOT = 12;

export const barX = (f: Frame, index: number) => f.left + xOf(f.view, f.right - f.left, index);

/** 칸의 높이를 나눈다. 가격 칸이 언제나 절반에 가깝게 남는다. */
export function layoutPanes(count: number, height: number, compact: boolean): { y0: number; y1: number }[] {
  const own = count - 1;
  const each = own > 0 ? Math.min(compact ? 64 : 110, Math.max(44, height * 0.2), (height * 0.55) / own) : 0;
  const main = Math.round(height - each * own);
  return Array.from({ length: count }, (_, i) =>
    i === 0 ? { y0: 0, y1: main } : { y0: Math.round(main + each * (i - 1)), y1: Math.round(main + each * i) });
}

/** 보이는 봉에 맞춘 가격 범위. 봉이 없으면 null */
export function priceRange(model: Model, kind: ChartKind, from: number, to: number): Range | null {
  let range: Range | null = null;
  for (let i = from; i <= to; i++) {
    const bar = model.bars[i]!;
    const low = kind === 'candle' ? bar[LOW] : bar[CLOSE];
    const high = kind === 'candle' ? bar[HIGH] : bar[CLOSE];
    range = range ? { min: Math.min(range.min, low), max: Math.max(range.max, high) } : { min: low, max: high };
  }
  if (!range) return null;
  const own = widen(range, tickSize(range.max) * 8);
  range = own;
  for (const layer of model.panes[0]!.layers) for (const line of layer.lines) range = extend(range, line.values, from, to)!;
  // 멀리 떨어진 지표까지 다 담으면 봉이 납작해진다. 위아래로 봉이 차지한 높이의 절반까지만 넓힌다
  const room = (own.max - own.min) / 2;
  range = { min: Math.max(range.min, own.min - room), max: Math.min(range.max, own.max + room) };
  for (const level of model.levels) if (level.pane === 0) range = reach(range, level.value);
  const base = model.base[model.now];
  return base === undefined || Number.isNaN(base) ? range : reach(range, base);
}

/** 가격이 아닌 칸의 범위. 보이는 값이 없으면 null */
function paneRange(model: Model, index: number, from: number, to: number): Range | null {
  const pane = model.panes[index]!;
  if (pane.fixed) return pane.fixed;
  let range: Range | null = null;
  for (const layer of pane.layers) for (const line of layer.lines) range = extend(range, line.values, from, to);
  if (!range) return null;
  const lines = [...pane.guides, ...(pane.fromZero ? [0] : []), ...model.levels.filter((l) => l.pane === index).map((l) => l.value)];
  range = extend(range, lines, 0, lines.length - 1)!;
  if (range.max > range.min) return range;
  return pane.fromZero ? { min: 0, max: 1 } : widen(range, Math.abs(range.max) * 0.02 || 1);
}

/**
 * 비교 선(코스피)의 왼쪽 축. 1% 의 높이가 가격 축의 1% 보다 커지지 않게 잡는다.
 * 축을 따로 두면 작은 움직임도 크게 그릴 수 있어서, 지수가 종목만큼 움직인 것처럼 보이는 것을 막는다.
 */
function compareScale(model: Model, price: Box, from: number, to: number): Scale | null {
  const values = model.compare?.lines[0]!.values;
  const range = values && extend(null, values, from, to);
  if (!range) return null;
  const base = model.base[to] || model.bars[to]?.[CLOSE] || price.max;
  const span = Math.max((range.max - range.min) * 1.1, ((price.max - price.min) / base) * 100, 0.1);
  const mid = (range.min + range.max) / 2;
  return { min: mid - span / 2, max: mid + span / 2, top: price.top, bottom: price.bottom };
}

export interface FrameInput {
  pen: Pen;
  model: Model;
  kind: ChartKind;
  /** 사고판 자리를 선 위의 점으로 찍을지. 아니면 봉 옆의 화살표다 */
  dots?: boolean;
  compact: boolean;
  view: Viewport;
  width: number;
  height: number;
  left: number;
  axisW: number;
  axisH: number;
  /** 왼쪽 위 범례의 크기 */
  legendH: number;
  legendW: number;
  /** 사용자가 축을 끌어 정한 가격 범위. null 이면 보이는 봉에 맞춘다 */
  manual: Range | null;
}

export function makeFrame(input: FrameInput): Frame {
  const { model, kind, dots, compact, view, width, height, left, axisW, axisH, legendH, legendW, manual } = input;
  const right = width - axisW;
  const bottom = height - axisH;
  const { from, to } = visibleRange(view, right - left, model.bars.length);
  const boxes = layoutPanes(model.panes.length, bottom, compact).map(({ y0, y1 }, i): Box => {
    const pane = model.panes[i]!;
    const range = from > to ? null : i > 0 ? paneRange(model, i, from, to) : (manual ?? priceRange(model, kind, from, to));
    const box = { ...(range ?? { min: 0, max: 1 }), blank: range === null, pane, y0, y1 };
    if (i > 0) return { ...box, top: y0 + 22, bottom: y1 - (pane.fromZero ? 0 : 6) };
    // 위에는 범례, 최고가, 매도 표시가, 아래에는 최저가와 매수 표시가 들어갈 자리를 비운다
    const flags = !compact && (dots ? 0 : model.deals.length) + model.marks.length > 0 ? 18 : 0;
    const piled = (Math.min(model.stacked, 3) - 1) * (compact ? DOT : NAMED);
    const small = model.marks.length > 0 ? 17 : 10; // 작은 차트는 이름 없이 점만 찍는다. 가장 높은 봉의 점도 잘리지 않게 한다
    const top = Math.min(legendH + (compact ? small : 24) + flags + Math.max(0, piled), (y1 - y0) * 0.4);
    return { ...box, top, bottom: Math.max(top + 1, y1 - (compact ? 14 : 26) - flags) };
  });
  return {
    pen: input.pen, model, kind, dots, compact, view, width, height, left, right, bottom, boxes, from, to,
    legend: { x0: left, x1: left + LEGEND_AT.left + legendW, y0: 0, y1: LEGEND_AT.top + legendH },
    compare: from <= to ? compareScale(model, boxes[0]!, from, to) : null,
  };
}

/**
 * 보이는 주문의 자리. 새것부터 준다. 멀리서 보면 표시가 겹쳐 봉을 덮으므로, apart(px) 보다 가까운 이웃은 새 주문의 표시에 모은다.
 */
export function gatherDeals(f: Frame, side: Side, apart = 8): { deal: Deal; x: number }[] {
  const out: { deal: Deal; x: number }[] = [];
  for (const deal of f.model.deals.toReversed()) {
    const x = barX(f, deal.index);
    if (deal.side !== side || x < f.left || x > f.right) continue;
    const newer = out.at(-1);
    if (newer && newer.x - x < apart) newer.deal.orders.unshift(...deal.orders);
    else out.push({ x, deal: { ...deal, orders: [...deal.orders] } });
  }
  return out;
}

/** y 가 속한 칸의 번호. 시간 축이면 -1 */
export const boxAt = (f: Frame, y: number) => f.boxes.findIndex((b) => y >= b.y0 && y < b.y1);
