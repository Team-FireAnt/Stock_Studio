import type { Epoch, Timeframe } from '../api/types';
import { barAt, lastAtOrBefore, TIME, type Bars } from './bars';
import { dayOf, dayOpen, isMinutes, isPeriod, sessionBar, sessionTime, TF_SECONDS } from './time';

/** 사용자가 차트에 그린 것. 화면 좌표가 아니라 시각과 가격으로 기억해서, 확대하거나 봉의 단위를 바꿔도 같은 자리에 있다. */
export interface Anchor {
  t: Epoch;
  price: number;
}
export type Shape =
  | { id: string; kind: 'trend' | 'rect'; a: Anchor; b: Anchor }
  | { id: string; kind: 'hline'; a: Anchor }
  | { id: string; kind: 'text'; a: Anchor; text: string };

export type Tool = 'cursor' | Shape['kind'] | 'measure' | 'eraser';

// ---- 시각과 봉 번호 --------------------------------------------------------------

/** 봉 번호의 시각. 마지막 봉보다 오른쪽이나 첫 봉보다 왼쪽은 이어서 센다. */
export function timeAt(bars: Bars, tf: Timeframe, index: number): Epoch {
  const inside = Math.max(0, Math.min(bars.length - 1, index));
  const t = bars[inside]![TIME];
  return index === inside ? t : away(bars, tf, t, index - inside);
}

/** timeAt 의 반대. 봉이 없는 시간이면 같은 날짜의 봉으로 보내고, 그날 봉이 없으면(휴일) 다음 봉으로 보낸다. */
export function indexOfTime(bars: Bars, tf: Timeframe, time: Epoch): number {
  const t = isPeriod(tf) ? dayOpen(time) : time; // 일봉부터는 하루 안의 시각을 가리지 않는다
  const last = bars.length - 1;
  if (t < bars[0]![TIME]) return Math.min(-1, barsBetween(bars, tf, bars[0]![TIME], t));
  const inside = barAt(bars, tf, t);
  if (inside >= 0) return inside;
  if (t >= bars[last]![TIME]) return last + Math.max(1, barsBetween(bars, tf, bars[last]![TIME], t));
  const before = lastAtOrBefore(bars, t);
  const onDay = (i: number) => dayOf(bars[i]![TIME]) === dayOf(t);
  return onDay(before) && !onDay(before + 1) ? before : before + 1;
}

/** 시각을 봉 by 개만큼 옮긴다. 아직 읽지 않은 옛 봉에 있는 점은 번호가 어림값이라 시간으로 옮긴다. */
export function moveTime(bars: Bars, tf: Timeframe, t: Epoch, by: number): Epoch {
  if (!by) return t; // 위아래로만 옮길 때, 더 짧은 봉에서 그린 점의 시각을 지금 봉의 시작으로 바꾸지 않는다
  const index = indexOfTime(bars, tf, t);
  return index < 0 ? away(bars, tf, t, by) : timeAt(bars, tf, index + by);
}

/**
 * t 에서 봉 by 개만큼 떨어진 시각. 봉이 없는 곳에서 쓴다. 밤과 주말은 빼고 센다.
 * 다만 분봉에서 그날의 남은 시간은 시계대로 센다. 장 마감 뒤에도 봉이 생길 수 있기 때문이다.
 */
function away(bars: Bars, tf: Timeframe, t: Epoch, by: number): Epoch {
  if (tf === 'tick') return t + by * pace(bars);
  const later = isMinutes(tf) && by > 0 ? t + by * TF_SECONDS[tf] : NaN;
  return dayOf(later) === dayOf(t) ? later : sessionTime(sessionBar(t, tf) + by, tf);
}

/** away 의 반대. from 에서 t 까지의 봉 수 */
function barsBetween(bars: Bars, tf: Timeframe, from: Epoch, t: Epoch): number {
  if (tf === 'tick') return Math.round((t - from) / pace(bars));
  if (isMinutes(tf) && t > from && dayOf(t) === dayOf(from)) return Math.round((t - from) / TF_SECONDS[tf]);
  return sessionBar(t, tf) - sessionBar(from, tf);
}

/** 체결 하나에 걸리는 시간(초). 그날의 최근 체결 100건으로 어림한다 */
function pace(bars: Bars): number {
  const last = bars.length - 1;
  let first = last;
  while (first > 0 && last - first < 100 && dayOf(bars[first - 1]![TIME]) === dayOf(bars[last]![TIME])) first--;
  return first === last ? 1 : Math.max(0.01, (bars[last]![TIME] - bars[first]![TIME]) / (last - first)); // 한 초에 다 몰렸어도 0 이 되지 않게
}

// ---- 화면 좌표와 맞닿음 -------------------------------------------------------------

export interface Point {
  x: number;
  y: number;
}
/** 시각과 가격을 지금 화면의 좌표로 바꾼다. */
export type Project = (anchor: Anchor) => Point;
/** 잡은 자리. a 와 b 는 끝점, body 는 몸통 */
export type Part = 'a' | 'b' | 'body';

const near = (p: Point, q: Point, reach: number) => Math.hypot(p.x - q.x, p.y - q.y) <= reach;

/** 점에서 선분까지의 거리 */
export function distanceToSegment(p: Point, a: Point, b: Point): number {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const along = dx || dy ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy))) : 0;
  return Math.hypot(p.x - a.x - along * dx, p.y - a.y - along * dy);
}

/** 네모의 네 꼭짓점. a 와 b 는 마주 보는 두 꼭짓점이다. */
const corners = (a: Point, b: Point): Point[] => [a, { x: b.x, y: a.y }, b, { x: a.x, y: b.y }];

/** 글자가 차지하는 네모 */
export interface TextBox {
  width: number;
  height: number;
}

/** 포인터가 닿은 부분. 닿지 않았으면 null. reach 는 몇 px 까지 닿은 것으로 볼지다. */
export function hitShape(shape: Shape, project: Project, p: Point, textBox: TextBox, reach = 7): Part | null {
  const a = project(shape.a);
  if (shape.kind === 'hline') return Math.abs(p.y - a.y) <= reach ? 'body' : null;
  if (shape.kind === 'text') {
    const beside = p.x < a.x - reach || p.x > a.x + textBox.width + reach;
    return !beside && Math.abs(p.y - a.y) <= textBox.height / 2 + reach ? 'body' : null;
  }
  const b = project(shape.b);
  if (near(p, a, reach + 2)) return 'a';
  if (near(p, b, reach + 2)) return 'b';
  if (shape.kind === 'trend') return distanceToSegment(p, a, b) <= reach ? 'body' : null;
  const c = corners(a, b);
  return c.some((corner, i) => distanceToSegment(p, corner, c[(i + 1) % 4]!) <= reach) ? 'body' : null;
}

/** 잡은 부분을 옮긴다. move 는 시각을 정해 둔 봉 수만큼 옮기는 함수이고, price 는 더할 가격이다. */
export function moveShape(shape: Shape, part: Part, move: (t: Epoch) => Epoch, price: number): Shape {
  const shift = (p: Anchor): Anchor => ({ t: move(p.t), price: p.price + price });
  if (shape.kind === 'hline') return { ...shape, a: { t: shape.a.t, price: shape.a.price + price } };
  if (shape.kind === 'text') return { ...shape, a: shift(shape.a) };
  return { ...shape, a: part === 'b' ? shape.a : shift(shape.a), b: part === 'a' ? shape.b : shift(shape.b) };
}

// ---- 재기 --------------------------------------------------------------------

export interface Measure {
  a: Anchor;
  b: Anchor;
}
/** 두 점 사이의 가격 차이, 퍼센트, 봉 수 */
export function measured({ a, b }: Measure, bars: Bars, tf: Timeframe): { price: number; pct: number; bars: number } {
  return { price: b.price - a.price, pct: ((b.price - a.price) / a.price) * 100, bars: indexOfTime(bars, tf, b.t) - indexOfTime(bars, tf, a.t) };
}
