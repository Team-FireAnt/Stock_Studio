import type { Side } from '../api/types';
import { inkOf } from './studies';
import { num } from '../format';
import { CLOSE, HIGH, LOW, OPEN } from './bars';
import { barX, DOT, gatherDeals, NAMED, type Frame, type Taken } from './frame';
import { filledAt, type Deal } from './model';
import { clamp, yOf } from './scale';
import { beforeName, spansDays } from './time';

/** 봉 위에 얹는 표시: 조건 구간, 기준선, 표시(mark), 사고판 자리, 최고·최저, 멈춘 시각 */

const DASH = [6, 4];
/** 표시와 글자를 그 봉에서 띄우는 거리 */
const GAP = 6;

export function paintBands(f: Frame) {
  const { ctx, theme } = f.pen;
  const half = f.view.barW / 2;
  ctx.globalAlpha = 0.18;
  for (const band of f.model.bands) {
    if (band.to < f.from || band.from > f.to) continue;
    const x = barX(f, band.from) - half;
    ctx.fillStyle = inkOf(theme, band.color);
    ctx.fillRect(x, 0, barX(f, band.to) + half - x, f.bottom); // 픽셀에 맞추지 않아야 1px 보다 좁은 구간이 줄무늬가 되지 않고 옅게 섞인다
  }
  ctx.globalAlpha = 1;
}

/** 보이는 기준선: 코드의 hline 과 견주는 앞의 종가 */
function levelsOf(f: Frame) {
  const { pen, model } = f;
  const base = model.base[model.now];
  const price = f.boxes[0]!;
  const lines = model.levels.map(({ pane, value, name, color }) => {
    const box = f.boxes[pane]!;
    return { y: yOf(box, value), box, name, color: inkOf(pen.theme, color) };
  });
  const name = `${spansDays(model.tf) ? beforeName(model.tf) : '전일'} 종가`;
  if (base) lines.push({ y: yOf(price, base), box: price, name, color: pen.theme.axis });
  return lines.filter(({ y, box }) => y >= box.y0 && y <= box.y1);
}

export function paintLevels(f: Frame) {
  for (const { y, color } of levelsOf(f)) f.pen.horizontal(y, f.left, f.right, color, DASH);
}

/**
 * 기준선의 이름. 값은 축의 이름표가 맡는다. 오른쪽 끝의 선 위에 적고, 봉이나 다른 글자가 있으면 선 아래와 왼쪽 가운데
 * 가까운 곳으로 비킨다. 자리가 없으면 봉은 덮지만, 다른 글자를 덮어야 하면 적지 않는다.
 */
function paintLevelNames(f: Frame, taken: Taken[]) {
  if (f.compact) return;
  const { pen } = f;
  const used = [...taken];
  const path = pricePath(f);
  for (const { y, box, name } of levelsOf(f)) {
    const half = pen.measure(name, { size: 11 }) / 2;
    const beside = (others: Taken[]) => [y - 9, y + 9].filter((at) => at > box.y0 + 6 && at < box.y1 - 6).map((at) => {
      let place = around(f.right - 8 - half, at, half, 6);
      for (let hit; (hit = others.find((t) => !apart(place, t)));) place = around(hit.x0 - 8 - half, at, half, 6);
      return place;
    }).filter((place) => place.x0 > f.left + 4).toSorted((a, b) => b.x1 - a.x1)[0];
    const spot = beside([...used, ...path]) ?? beside(used);
    if (!spot) continue;
    pen.text(name, spot.x1, (spot.y0 + spot.y1) / 2, { color: pen.theme.text2, size: 11, align: 'right', halo: true });
    used.push(spot);
  }
}

/** 봉이나 선이 지나가는 자리. 단위가 길수록 마지막 봉이 앞의 종가 가까이에서 시작해서, 비키지 않으면 그 선의 이름이 봉을 덮는다. */
function pricePath(f: Frame): Taken[] {
  const { barW } = f.view;
  const { bars, closes } = f.model;
  const box = f.boxes[0]!;
  if (barW < 3) return []; // 봉이 실처럼 가늘면 그 위에 적어도 읽힌다
  return bars.slice(f.from, f.to + 1).map((bar, k) => {
    const i = f.from + k;
    const [a, b] = f.kind === 'candle' ? [bar[HIGH], bar[LOW]] : [closes[i]!, closes[Math.max(0, i - 1)]!];
    const x = barX(f, i);
    return { x0: x - barW / 2, x1: x + barW / 2, y0: yOf(box, Math.max(a, b)), y1: yOf(box, Math.min(a, b)) };
  });
}

/** 지금 가격의 가로 점선 */
export function paintLastPrice(f: Frame, color: string) {
  const last = f.model.closes[f.model.now];
  const box = f.boxes[0]!;
  if (last === undefined) return;
  const y = yOf(box, last);
  if (y > box.y0 && y < box.y1) f.pen.horizontal(y, f.left, f.right, color, [2, 3]);
}

// ---- 표시와 글자 -----------------------------------------------------------------

const around = (x: number, y: number, w: number, h: number): Taken => ({ x0: x - w, x1: x + w, y0: y - h, y1: y + h });
const apart = (a: Taken, b: Taken) => a.x0 >= b.x1 || a.x1 <= b.x0 || a.y0 >= b.y1 || a.y1 <= b.y0;
const isFree = (r: Taken, taken: Taken[]) => taken.every((t) => apart(r, t));

/** 봉 위에 이미 쌓은 표시의 높이. 같은 봉에 여러 표시가 있어도 겹치지 않는다. */
type Stack = Map<number, number>;

/** 조건이 참인 봉의 점. 이어지는 점에는 맨 앞에만 이름을 적는다. 이름과 색은 범례에도 있다. */
function paintMarks(f: Frame, stack: Stack): Taken[] {
  const { pen, model } = f;
  const { barW } = f.view;
  const box = f.boxes[0]!;
  const r = barW < 3 ? 2 : 4; // 멀리서 볼 때는 봉을 덮지 않게 작게 찍는다
  const dots = new Map<string, number>(); // 이름마다 마지막으로 찍은 x
  const taken: Taken[] = [];
  const names: Taken[] = [];
  for (const mark of model.marks) {
    if (mark.index < f.from || mark.index > f.to) continue;
    const x = barX(f, mark.index);
    if (x - (dots.get(mark.name) ?? -Infinity) < r * 1.5) continue;
    dots.set(mark.name, x);
    const lowest = yOf(box, model.bars[mark.index]![HIGH]) - GAP - 5;
    let y = lowest - (stack.get(mark.index) ?? 0);
    // 옆 봉에 적은 이름을 덮게 되면 그 위로 올린다. 이름은 한 번만 적지만 점은 봉마다 있어서 이름이 자리를 먼저 갖는다
    for (const name of names.toSorted((a, b) => b.y0 - a.y0)) if (!apart(around(x, y, r + 1, r + 1), name)) y = name.y0 - r - 1;
    pen.dot(x, y, r, inkOf(pen.theme, mark.color), pen.theme.bg);
    taken.push(around(x, y, r + 1, r + 1));

    let named = false;
    if (!f.compact && mark.since * barW > 100) {
      const half = pen.measure(mark.name, { size: 11, weight: 600 }) / 2;
      const at = clamp(x, f.left + half + 3, f.right - half - 3); // 차트의 끝에서 잘리지 않게 안으로 당긴다
      const text = around(at, y - 13, half + 3, 6);
      const besideDeal = model.deals.some((d) => d.side === 'sell' && Math.abs(barX(f, d.index) - x) < half + 18);
      named = !besideDeal && isFree(text, [f.legend, ...taken]);
      if (named) {
        pen.text(mark.name, at, y - 13, { color: pen.theme.text, size: 11, weight: 600, align: 'center', halo: true });
        taken.push(text);
        names.push(text);
      }
    }
    stack.set(mark.index, lowest - y + (named ? NAMED : DOT));
  }
  return taken;
}

/** 보이는 구간의 최고가와 최저가. 화면 밖으로 나가지 않게 가운데를 향해 적고, 다른 표시가 있으면 비킨다. 자리가 없으면 적지 않는다. */
function paintExtremes(f: Frame, taken: Taken[]): Taken[] {
  const { bars } = f.model;
  const { pen } = f;
  const box = f.boxes[0]!;
  if (f.compact || f.to - f.from < 4) return [];
  let high = f.from;
  let low = f.from;
  for (let i = f.from; i <= f.to; i++) {
    if (bars[i]![HIGH] > bars[high]![HIGH]) high = i;
    if (bars[i]![LOW] < bars[low]![LOW]) low = i;
  }
  if (bars[high]![HIGH] === bars[low]![LOW]) return [];
  const written: Taken[] = [];
  for (const [name, i, price, away] of [['최고', high, bars[high]![HIGH], -1], ['최저', low, bars[low]![LOW], 1]] as const) {
    const x = barX(f, i);
    if (x < f.left || x > f.right) continue;
    const text = `${name} ${num(price)}`;
    const half = pen.measure(text, { size: 11 }) / 2;
    const way = x < (f.left + f.right) / 2 ? 1 : -1;
    // 봉에서 가까운 자리부터, 옆으로 조금씩 비키다가 한 줄 더 떨어진 곳을 본다
    const spots = [9, 23, 37].flatMap((dy) => [6, 14, 22, 30, 38].map((dx) => ({ x: x + way * (dx + half), y: yOf(box, price) + away * dy })));
    const spot = spots.find((p) => p.y > box.y0 + 6 && p.y < box.y1 - 6 && isFree(around(p.x, p.y, half, 6), [...taken, ...written]));
    if (!spot) continue;
    pen.text(text, spot.x, spot.y, { color: pen.theme.text2, size: 11, align: 'center', halo: true });
    written.push(around(spot.x, spot.y, half, 6));
  }
  return written;
}

/** 화면에 그린 주문 표시와 그 자리. 포인터가 올라왔는지 볼 때 쓴다. */
export interface DealBox {
  deal: Deal;
  x: number;
  y: number;
  /** 표시 너비의 절반 */
  half: number;
  /** 옆의 점과 겹친 점이면, 함께 겹친 점들의 번호와 펼쳤을 때의 자리 */
  pile?: number;
  open?: { x: number; y: number };
}

const ARROW = 5;

/**
 * 사고판 자리. 산 것은 봉 아래에서 위를, 판 것은 봉 위에서 아래를 가리킨다. 빨강과 파랑은 오름과 내림에만 쓰므로
 * 먹색을 칠한 표시가 매수, 속이 빈 표시가 매도다. 글자는 옆의 표시를 가리지 않을 때만, 새 주문부터 적는다.
 */
const DEAL_DOT = 4.5;

/** 점 하나. 산 것은 빨강, 판 것은 파랑이다 */
function paintDot({ pen: { ctx, theme } }: Frame, side: Side, x: number, y: number) {
  ctx.beginPath();
  ctx.arc(x, y, DEAL_DOT, 0, Math.PI * 2);
  ctx.fillStyle = side === 'buy' ? theme.up : theme.down;
  ctx.fill();
  ctx.strokeStyle = theme.bg;
  ctx.lineWidth = 1.25;
  ctx.stroke();
}

/**
 * 선 위의 점. 봉마다 그 봉의 종가 자리에 찍는다. 옆으로 겹치는 점들은 그대로 겹쳐 두고, 펼쳤을 때의 자리만 적어 둔다.
 * 펼치면 가장 나중 것이 선 위에 있고 위로 쌓여서, 위에서 아래로 읽으면 일어난 순서다.
 */
function paintDealDots(f: Frame): DealBox[] {
  const { model } = f;
  const box = f.boxes[0]!;
  const seen = model.deals
    .map((deal) => ({ deal, x: barX(f, deal.index), at: filledAt(deal.orders[0]!) }))
    .filter(({ x }) => x >= f.left && x <= f.right)
    .sort((a, b) => a.at - b.at);
  const piles: (typeof seen)[] = [];
  for (const one of seen) {
    const pile = piles.at(-1);
    if (pile && one.x - pile[0]!.x < DEAL_DOT * 2) pile.push(one);
    else piles.push([one]);
  }
  const foot = (index: number) => yOf(box, (model.bars[index] ?? model.bars.at(-1)!)[CLOSE]);
  const dots = piles.flatMap((pile, no) => {
    const last = pile.at(-1)!;
    return pile.map(({ deal, x }, k): DealBox => ({
      deal, x, y: foot(deal.index), half: DEAL_DOT,
      ...(pile.length > 1 && { pile: no, open: { x: last.x, y: foot(last.deal.index) - (pile.length - 1 - k) * (DEAL_DOT * 2 + 1) } }),
    }));
  });
  for (const { deal, x, y } of dots) paintDot(f, deal.side, x, y);
  return dots;
}

/** 펼친 점들. 겹쳐 있던 자리 위에 덧그린다 */
export function paintOpenDeals(f: Frame, dots: readonly DealBox[]) {
  for (const { deal, x, y } of dots) paintDot(f, deal.side, x, y);
}

function paintDeals(f: Frame, side: Side, stack: Stack, taken: Taken[]): DealBox[] {
  const { pen, model } = f;
  const { ctx, theme } = pen;
  const box = f.boxes[0]!;
  const buy = side === 'buy';
  const way = buy ? 1 : -1;
  const spots = gatherDeals(f, side);
  let free = f.right; // 여기부터 왼쪽은 비어 있다
  return spots.map(({ deal, x }, k) => {
    const bar = model.bars[deal.index] ?? model.bars.at(-1)!;
    const edge = yOf(box, buy ? Math.min(bar[LOW], deal.price) : Math.max(bar[HIGH], deal.price)) - (buy ? 0 : (stack.get(deal.index) ?? 0));
    const tip = buy ? Math.min(edge + GAP, box.y1 - 26) : Math.max(edge - GAP, box.y0 + 26);
    const label = `${buy ? '매수' : '매도'}${deal.orders.length > 1 ? ` ${deal.orders.length}건` : ''}`;
    const wide = pen.measure(label, { size: 11, weight: 700 }) / 2 + 5;
    const older = spots[k + 1];
    const fits = !f.compact && x + wide < free && x - wide > Math.max(f.left, older ? older.x + ARROW + 3 : 0)
      && isFree(around(x, tip + way * 14.5, wide, 9), taken);
    const half = fits ? wide : ARROW;
    free = x - half - 3;

    ctx.fillStyle = buy ? theme.ink : theme.bg;
    ctx.strokeStyle = theme.ink;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    if (fits) {
      ctx.roundRect(x - half, buy ? tip + 6 : tip - 23, half * 2, 17, 5);
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
    }
    ctx.moveTo(x - ARROW, tip + way * 7);
    ctx.lineTo(x, tip);
    ctx.lineTo(x + ARROW, tip + way * 7);
    if (!fits) ctx.closePath();
    ctx.fill();
    ctx.stroke();
    if (fits) pen.text(label, x, tip + way * 14.5, { color: buy ? theme.onInk : theme.ink, size: 11, weight: 700, align: 'center' });

    // 실제로 체결된 가격. 봉이 가늘 때는 이웃한 봉까지 가리므로 긋지 않는다
    if (f.view.barW >= 3) {
      pen.line(x - 6, yOf(box, deal.price), x + 6, yOf(box, deal.price), theme.bg, [], 4);
      pen.line(x - 5, yOf(box, deal.price), x + 5, yOf(box, deal.price), theme.ink, [], 2);
    }
    return { deal, x, half, y: tip + way * 12 };
  });
}

export function paintNotes(f: Frame): DealBox[] {
  const stack: Stack = new Map();
  const marks = paintMarks(f, stack);
  const spotOf = (d: DealBox) => around(d.x, d.y, d.half + 3, 12);
  const buys = f.dots ? paintDealDots(f) : paintDeals(f, 'buy', stack, [f.legend]);
  const deals = f.dots ? buys : [...buys, ...paintDeals(f, 'sell', stack, [f.legend, ...buys.map(spotOf)])];
  const taken = [f.legend, ...marks, ...deals.map(spotOf)];
  if (f.kind === 'candle') taken.push(...paintExtremes(f, taken));
  paintLevelNames(f, taken);
  return deals;
}

/** 디버거가 멈춘 시각. 그 뒤의 봉은 흐리게 덮고, 끝난 마지막 봉의 오른쪽에 점선을 긋는다. */
export function paintCursor(f: Frame): number | null {
  const { cursor } = f.model;
  if (!cursor) return null;
  const x = barX(f, cursor.index) + f.view.barW / 2;
  const edge = Math.max(f.left, x);
  if (edge < f.right) f.pen.fill(edge, 0, f.right - edge, f.bottom, f.pen.theme.bg, 0.68);
  if (x < f.left || x > f.right) return null;
  f.pen.vertical(x, 0, f.bottom, f.pen.theme.ink, [5, 4], 1.5);
  return x;
}

/** 지금 가격의 색. 견줄 앞의 종가를 모르면 첫 봉의 시가와 견준다. 그래서 봉이 하나뿐이면 그 봉의 색과 같다 */
export const closeColor = (f: Frame) => {
  const last = f.model.closes[f.model.now] ?? 0;
  const base = f.model.base[f.model.now] || (f.model.bars[0]?.[OPEN] ?? last);
  return last > base ? f.pen.theme.up : last < base ? f.pen.theme.down : f.pen.theme.flat;
};
