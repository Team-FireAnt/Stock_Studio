import type { BarTuple, Drawings, Epoch, Order, Side, Timeframe, Unit } from '../api/types';
import { num, pct, short } from '../format';
import { CLOSE, closedCount, column, countBefore, endOf, HIGH, lastAtOrBefore, previousCloses, TIME, type Bars } from './bars';
import { computeStudy, decimal, warmup, isHex, type Color, type Layer, type Pane, type Study } from './studies';
import { studyKey, VM_LINES, type StudyLines } from './studyCode';
import { dayEnd, dayStarts, spansDays } from './time';

/** 봉과 함께 견주어 볼 퍼센트 선 */
export interface Compare {
  name: string;
  points: [Epoch, number][];
}

export interface ModelInput {
  symbol: string;
  tf: Timeframe;
  bars: BarTuple[];
  prevClose?: number | null;
  studies?: Study[];
  drawings?: Drawings;
  orders?: Order[];
  compare?: Compare;
  cursor?: Epoch | null;
  hideAfterCursor?: boolean;
  /** 브라우저의 VM 이 계산한 지표의 선(#139). null 은 아직 답이 없는 것이고, 주지 않으면 화면이 직접 계산한다 */
  lines?: StudyLines | null;
}

/** 조건이 참인 구간의 배경 */
export interface Band {
  from: number;
  to: number;
  name: string;
  color: Color;
}
export interface Level {
  id: string;
  value: number;
  name: string;
  color: Color;
  /** 그릴 칸의 번호 */
  pane: number;
}
/** 조건이 참인 봉. 왼쪽 봉부터 차례로 둔다 */
export interface Mark {
  index: number;
  name: string;
  color: Color;
  /** 이름이 같은 앞의 표시에서 떨어진 봉 수. 첫 표시는 Infinity */
  since: number;
}
/** 봉 하나에서 같은 방향으로 체결된 주문들 */
export interface Deal {
  index: number;
  side: Side;
  /** 수량으로 가중한 평균 체결가 */
  price: number;
  /** 먼저 체결된 것부터 */
  orders: Order[];
}

/** 화면 크기와 상관없이 정해지는 것. 봉이나 지표가 바뀔 때만 다시 만들고, 끌거나 확대할 때는 그대로 쓴다. */
export interface Model {
  symbol: string;
  tf: Timeframe;
  bars: Bars;
  closes: Float64Array;
  /** 가장 비쌌던 가격. 가격 축의 너비를 정한다 */
  highest: number;
  /** 날마다 첫 봉의 번호 */
  days: number[];
  /** 봉마다 견줄 앞의 종가. 분봉과 틱은 그날의 전일 종가, 일봉부터는 바로 앞 봉의 종가다. 모르면 NaN */
  base: Float64Array;
  /** [0] 은 언제나 가격 */
  panes: Pane[];
  bands: Band[];
  levels: Level[];
  marks: Mark[];
  /** 봉 하나에 겹친 표시의 가장 많은 수 */
  stacked: number;
  deals: Deal[];
  compare: Layer | null;
  /** index 는 멈춘 시각까지 끝난 마지막 봉 */
  cursor: { t: Epoch; index: number } | null;
  /** 지금 가격으로 보여 줄 봉. 멈춰 있으면 멈춘 봉이다. 그 뒤의 봉은 아직 모르는 것이라서 그날의 마지막 가격을 적으면 안 된다. 없으면 -1 */
  now: number;
  /** 화면의 첫 봉보다 이만큼 앞의 봉부터 있어야 지표의 값이 정해진다 */
  warmup: number;
}

export function buildModel(input: ModelInput): Model {
  const { symbol, tf, drawings, cursor = null } = input;
  const closed = cursor === null ? input.bars.length : closedCount(input.bars, tf, cursor);
  const hiding = cursor !== null && input.hideAfterCursor === true;
  const bars = hiding ? input.bars.slice(0, closed) : input.bars;
  const known = (t: Epoch) => !hiding || t <= cursor;

  const allDays = dayStarts(input.bars);
  const base = previousCloses(input.bars, allDays, spansDays(tf) ? null : (input.prevClose ?? null)).subarray(0, bars.length);
  const days = allDays.filter((i) => i < bars.length);
  const closes = column(bars, CLOSE);

  const panes: Pane[] = [{ id: 'price', unit: 'price', layers: [], guides: [], axis: num }];
  for (const study of input.studies ?? []) {
    const { layer, pane } = computeStudy(study, { bars, closes, days, tf }, vmLinesOf(study, bars, input.lines));
    if (pane) panes.push({ ...pane, layers: [layer] });
    else panes[0]!.layers.push(layer);
  }
  for (const plot of drawings?.plots ?? []) {
    if (plot.symbol !== symbol) continue;
    const text = UNIT_TEXT[plot.unit];
    const values = alignPoints(bars, tf, plot.points, drawings!.interval);
    const layer: Layer = { id: plot.id, label: plot.name, text, lines: [{ name: '', color: colorName(plot.color), look: 'line', values }] };
    const unit = plot.pane === 'price' ? 'price' : plot.unit;
    // 단위가 같으면 이미 있는 칸에 함께 그린다. 거래량 평균은 거래량 막대 위에 놓여야 견줄 수 있다.
    const home = panes.find((p) => p.unit === unit);
    if (home) home.layers.push(layer);
    else {
      const axis = unit === 'quantity' ? short : text;
      panes.push({ id: `plot-${unit}`, unit, layers: [layer], axis, guides: [] });
    }
  }

  const marks = (drawings?.marks ?? []).filter((m) => m.symbol === symbol)
    .flatMap((m) => toMarks(bars, tf, m, drawings!.interval)).sort((a, b) => a.index - b.index);
  return {
    symbol, tf, bars, closes, days, base, panes, highest: bars.reduce((most, b) => Math.max(most, b[HIGH]), 0),
    bands: (drawings?.highlights ?? []).filter((h) => h.symbol === symbol).flatMap((h) => toBands(bars, tf, h, drawings!.interval)),
    levels: bars.length ? toLevels(panes, symbol, drawings) : [],
    marks, stacked: mostInARow(marks.map((m) => m.index)),
    deals: toDeals(input.bars, tf, (input.orders ?? []).filter((o) => o.symbol === symbol && known(filledAt(o)))),
    compare: input.compare ? compareLayer(bars, tf, input.compare, known) : null,
    cursor: cursor === null ? null : { t: cursor, index: closed - 1 },
    now: closed - 1,
    warmup: Math.max(0, ...(input.studies ?? []).map(warmup)),
  };
}

// ---- VM 이 계산한 지표 ------------------------------------------------------------

/** 시각이 t 와 같거나 늦은 첫 자리. timeAt 은 자리의 시각을 준다 */
function firstAt(length: number, timeAt: (i: number) => number, t: number): number {
  let lo = 0;
  let hi = length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (timeAt(mid) < t) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/**
 * 계산해 둔 선이 지금의 봉에서 몇 칸 밀려 있는지. times 는 계산에 넣은 봉들의 시작 시각이다.
 * 계산한 뒤에 새 봉이 붙거나 옛 봉을 앞에 더 읽으면 봉이 달라진다. 그때도 겹치는 봉의 값은 그대로 쓰고, 새 답이 오면 바꾼다.
 * 겹치는 곳을 찾지 못하면 null 이다.
 */
function shiftOf(bars: Bars, times: Float64Array): number | null {
  if (!times.length || !bars.length) return null;
  const k = firstAt(bars.length, (i) => bars[i]![TIME], times[0]!);
  if (bars[k]?.[TIME] === times[0]) return k;
  const j = firstAt(times.length, (i) => times[i]!, bars[0]![TIME]);
  return times[j] === bars[0]![TIME] ? -j : null;
}

/**
 * 지표 하나의 VM 선을 지금의 봉에 맞춘 것. VM 을 쓰지 않으면(lines 가 undefined) undefined 라서 화면이 직접 계산한다.
 * 아직 답이 없거나 이 지표의 답이 없으면 값없음(NaN)으로 채워, 답이 올 때까지 그리지 않는다.
 */
function vmLinesOf(study: Study, bars: Bars, lines: StudyLines | null | undefined): Float64Array[] | undefined {
  const count = VM_LINES[study.kind];
  if (lines === undefined || count === 0) return undefined;
  const found = lines?.lines.get(studyKey(study));
  const shift = found && lines ? shiftOf(bars, lines.times) : null;
  return Array.from({ length: count }, (_, n) => {
    const from = found?.[n];
    if (!from || shift === null) return new Float64Array(bars.length).fill(NaN);
    if (shift === 0 && from.length >= bars.length) return from.subarray(0, bars.length);
    const out = new Float64Array(bars.length).fill(NaN);
    for (let i = Math.max(0, shift); i < bars.length && i - shift < from.length; i++) out[i] = from[i - shift]!;
    return out;
  });
}

// ---- 코드가 그린 것 ---------------------------------------------------------------

/** 값의 단위마다 숫자를 적는 법. 비율은 0.03 이 3% 다. */
const UNIT_TEXT: Record<Unit, (v: number) => string> = {
  price: num, quantity: num, money: (v) => `${short(v)}원`, ratio: (v) => pct(v * 100), number: decimal,
};

const COLORS: readonly string[] = ['red', 'blue', 'green', 'orange', 'yellow', 'purple', 'pink', 'teal', 'gray'];
/** 아는 이름과 #RRGGBB 는 그대로 그린다. 그 밖의 값은 무슨 색인지 알 수 없어 회색으로 그린다 */
const colorName = (name: string): Color => (COLORS.includes(name) || isHex(name) ? (name as Color) : 'gray');

/**
 * [시각, 값] 목록을 차트의 봉마다 하나로 맞춘다. 봉 하나에 여러 값이 있으면 마지막 것을 쓰고, null 이 온 봉에서는 선이 끊긴다.
 * 값 하나는 interval 분 동안 쓴다(5분봉 전략의 값은 1분봉 다섯 개에 걸친다). interval 이 없으면 다음 값이 올 때까지 이어 쓴다.
 */
export function alignPoints(bars: Bars, tf: Timeframe, points: readonly (readonly [Epoch, number | null])[], interval?: number): Float64Array {
  const out = new Float64Array(bars.length).fill(NaN);
  let next = 0; // 아직 지나지 않은 첫 값
  for (let i = 0; i < bars.length; i++) {
    const start = bars[i]![TIME];
    const end = endOf(bars[i]!, tf);
    while (next < points.length && points[next]![0] < end) next++;
    const point = points[next - 1];
    if (!point) continue;
    const lasts = interval === undefined ? next < points.length : point[0] + interval * 60 > start;
    if (lasts || point[0] >= start) out[i] = point[1] ?? NaN;
  }
  return out;
}

function toBands(bars: Bars, tf: Timeframe, h: Drawings['highlights'][number], interval: number): Band[] {
  const out: Band[] = [];
  for (const [start, end] of h.ranges) {
    const at = lastAtOrBefore(bars, start);
    const from = at >= 0 && start < endOf(bars[at]!, tf) ? at : at + 1;
    const to = lastAtOrBefore(bars, end + interval * 60 - 1);
    const last = out.at(-1);
    // 봉이 길면 한 봉에 구간이 여럿 든다. 겹쳐 칠하면 옅은 배경이 짙어져 봉을 가리므로 하나로 잇는다
    if (last && from <= last.to) last.to = Math.max(last.to, to);
    else if (from <= to) out.push({ from, to, name: h.name, color: colorName(h.color) });
  }
  return out;
}

/** 조건은 전략의 봉이 끝나야 알 수 있으므로, 더 짧은 봉의 차트에서는 그 안의 마지막 봉에 붙인다. 긴 봉에 여러 번 들면 하나만 찍는다. */
function toMarks(bars: Bars, tf: Timeframe, m: Drawings['marks'][number], interval: number): Mark[] {
  const found = [...new Set(m.times.flatMap((t) => {
    const index = lastAtOrBefore(bars, t + interval * 60 - 1);
    return index >= 0 && t < endOf(bars[index]!, tf) ? [index] : [];
  }))];
  return found.map((index, k) => ({ index, name: m.name, color: colorName(m.color), since: index - (found[k - 1] ?? -Infinity) }));
}

/** 같은 수가 잇달아 나온 가장 긴 길이 */
function mostInARow(sorted: number[]): number {
  let most = 0;
  let run = 0;
  sorted.forEach((n, i) => {
    run = n === sorted[i - 1] ? run + 1 : 1;
    most = Math.max(most, run);
  });
  return most;
}

/** 단위가 같은 칸에 긋는다. 그 단위의 선이 하나도 없으면 그을 자리가 없어 뺀다. */
function toLevels(panes: Pane[], symbol: string, drawings?: Drawings): Level[] {
  return (drawings?.hlines ?? []).flatMap((h) => {
    const pane = panes.findIndex((p) => p.unit === h.unit);
    return h.symbols.includes(symbol) && pane >= 0 ? [{ id: h.id, value: h.value, name: h.name, color: colorName(h.color), pane }] : [];
  });
}

function compareLayer(bars: Bars, tf: Timeframe, compare: Compare, known: (t: Epoch) => boolean): Layer {
  const points = compare.points.filter(([t]) => known(t));
  const values = alignPoints(bars, tf, points);
  return { id: 'compare', label: compare.name, text: (v) => pct(v), lines: [{ name: '', color: 'gray', look: 'dash', values, daily: true }] };
}

// ---- 주문 --------------------------------------------------------------------

export const filledAt = (o: Order): Epoch => o.fills[0]?.t ?? o.t;

/**
 * 체결된 주문을 봉과 방향으로 묶는다. 아직 봉이 만들어지기 전에 체결됐으면 마지막 봉의 바로 다음 자리에 둔다.
 * 틱에는 기다릴 봉이 없으므로, 주문이 체결된 초까지 시장에서 마지막으로 체결된 것에 붙인다.
 */
function toDeals(bars: Bars, tf: Timeframe, orders: Order[]): Deal[] {
  const out = new Map<string, Deal>();
  const last = bars.at(-1);
  if (!last) return [];
  const end = tf === 'tick' ? dayEnd(last[TIME]) : endOf(last, tf);
  for (const order of orders.toSorted((a, b) => filledAt(a) - filledAt(b))) {
    const t = filledAt(order);
    if (!order.filled || order.avg_price === null || t < bars[0]![TIME] || t >= end + (end - last[TIME])) continue;
    const index = t >= end ? bars.length : countBefore(bars, Math.floor(t) + 1) - 1;
    const key = `${index}${order.side}`;
    const deal = out.get(key) ?? { index, side: order.side, price: 0, orders: [] };
    const held = deal.orders.reduce((n, o) => n + o.filled, 0);
    deal.price = (deal.price * held + order.avg_price * order.filled) / (held + order.filled);
    deal.orders.push(order);
    out.set(key, deal);
  }
  return [...out.values()].sort((a, b) => a.index - b.index);
}
