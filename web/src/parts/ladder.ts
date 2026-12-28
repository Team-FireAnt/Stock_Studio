import type { Book, Quote } from '../api/types';
import { tickSize, toTick } from '../chart/scale';
import { clamp } from '../ui/number';

/** 호가창에 무엇을 어느 줄에 적을지의 계산. 그리는 일은 OrderBook.tsx 가 한다 */

export type Side = 'ask' | 'bid';

/** 호가창의 줄 하나 */
export interface Level {
  /** 줄을 알아보는 이름. 가격이 지나가서 매수였던 줄이 매도가 되어도 같은 줄이다 */
  id: string;
  price: number;
  side: Side;
  /** 그 가격에 걸린 잔량. 호가는 양쪽으로 열 단계까지만 오므로, 그 바깥은 알 수 없어서 null 이다 */
  quantity: number | null;
  /** 가장 많은 잔량을 1 로 본 크기 */
  size: number;
}

export interface Ladder {
  /** 언제나 맨 위와 맨 아래에 보이는 상한가와 하한가. 모르는 날에는 둘 다 null 이다 */
  upper: Level | null;
  lower: Level | null;
  /** 그 사이의 줄. 비싼 것부터다 */
  levels: Level[];
  /** levels 에서 매도가 끝나고 매수가 시작하는 자리 */
  middle: number;
}

/**
 * 지금 가격은 그 호가를 보고 마지막으로 체결된 가격이다. 시세(quote)는 정규장의 것이라, 장 마감 뒤의 호가에는 함께 온 가격을 쓴다.
 */
const nowOf = ({ session, price: last }: Book, { price }: Pick<Quote, 'price'>) => (session === 'regular' ? price : last ?? price);

/** 주문이 하나도 없는 호가. 호가 데이터가 없어도 이것으로 상한가부터 하한가까지의 가격을 그린다 */
export const emptyBook = (symbol: string): Book => ({
  symbol, t: 0, session: 'regular', price: null, asks: [], bids: [], total_ask: 0, total_bid: 0, base: null,
});

/** from 부터 to 까지의 모든 호가. 비싼 것부터고 두 끝도 들어 있다 */
function ticks(from: number, to: number): number[] {
  const out: number[] = [];
  for (let price = from; price >= to; price -= tickSize(price - 1)) out.push(price);
  return out;
}

/** 폭도 호가도 모르는 날에 지금 가격의 위와 아래로 그릴 줄 수 */
const AROUND = 50;
function around(now: number): number[] {
  let [top, bottom] = [toTick(now), toTick(now)];
  for (let i = 0; i < AROUND; i += 1) {
    top += tickSize(top);
    bottom = Math.max(1, bottom - tickSize(bottom - 1));
  }
  return ticks(top, bottom);
}

/**
 * 상한가부터 하한가까지의 줄. 받은 열 단계는 사이가 벌어져 있어도 붙여 두고, 그 바깥은 한 호가씩 잇는다.
 * 상한가에서 거래될 때처럼 한쪽 호가가 없어도 마찬가지다. 폭을 모르는 날에는 받은 단계뿐이고, 그것도 없으면 지금 가격의 둘레다.
 */
export function ladder(book: Book, quote: Pick<Quote, 'price' | 'upper_limit' | 'lower_limit'>): Ladder {
  const { asks, bids } = book;
  const most = Math.max(1, ...[...asks, ...bids].map(([, quantity]) => quantity));
  const cheapest = asks[0]?.[0] ?? Infinity;
  const taken = (side: Side) => ([price, quantity]: [number, number]): Level => ({
    // 두 거래소의 호가를 합친 것이라 같은 가격이 양쪽에 있을 수 있다. 그때도 이름은 서로 달라야 한다
    id: side === 'bid' && price >= cheapest ? `${price} bid` : `${price}`, price, side, quantity, size: quantity / most,
  });
  const orders = [...asks.map(taken('ask')).reverse(), ...bids.map(taken('bid'))];

  const { upper_limit: top, lower_limit: bottom } = book.base ?? quote;
  const now = nowOf(book, quote) ?? bottom ?? 0; // 주문이 하나도 없으면 여기서 매도와 매수를 나눈다
  const highest = orders[0]?.price ?? now;
  const lowest = orders.at(-1)?.price ?? now + 1;
  const blank = (side: Side) => (price: number): Level => ({ id: `${price}`, price, side, quantity: null, size: 0 });
  // 호가가 이 폭을 벗어났으면 폭이 틀린 것이다. 액면분할로 기준가가 바뀐 날이 그렇다
  if (top === null || bottom === null || top <= bottom || highest > top || lowest < bottom) {
    const levels = orders.length || !now ? orders : around(now).map((price) => blank(price > now ? 'ask' : 'bid')(price));
    return { upper: null, lower: null, levels, middle: levels.filter((l) => l.side === 'ask').length };
  }
  const every = ticks(top, bottom);
  const levels = [
    ...every.filter((price) => price > highest).map(blank('ask')),
    ...orders,
    ...every.filter((price) => price < lowest).map(blank('bid')),
  ];
  const [upper, lower] = [levels.shift()!, levels.pop()!];
  return { upper, lower, levels, middle: levels.filter((l) => l.side === 'ask').length };
}

// ---- 자리 --------------------------------------------------------------------

/** 머리와 합계의 높이(px) */
export const END = 26;
/** 줄의 높이는 이 안에서만 변한다(px). 더 낮으면 누르기 어렵고, 더 높으면 스무 줄이 한눈에 들어오지 않는다 */
const [LOW, HIGH] = [20, 30];

/**
 * 상자의 높이에서 줄의 높이와, 가운데에서 위아래로 몇 줄씩 보일지를 정한다. 줄의 높이는 하나뿐인 정수라 어느 브라우저에서나 간격이 같다.
 * 보통은 위아래로 rows 줄씩이고, 상자가 낮으면 줄이고 높으면 늘려서 빈자리를 남기지 않는다. fixed 는 상한가와 하한가의 줄 수다.
 */
export function fitRows(height: number, rows: number, fixed: number): { row: number; each: number } {
  const room = height - 2 * END;
  const least = Math.ceil((room / HIGH - fixed) / 2);
  const most = Math.floor((room / LOW - fixed) / 2);
  const each = Math.max(1, Math.min(Math.max(rows, least), most));
  return { row: clamp(Math.floor(room / (2 * each + fixed)), LOW, HIGH), each };
}

/** 사용자가 스크롤해 둔 자리. 목록의 맨 위에 보이는 줄과, 거기서 몇 줄 더 내려왔는지다. 위에서 줄이 늘거나 줄어도 그 가격을 찾아간다 */
export interface Spot {
  level: Level;
  past: number;
}

/** 목록의 그 자리. 줄이 하나도 없으면 null */
export function spotAt(levels: Level[], place: number): Spot | null {
  const i = clamp(Math.floor(place), 0, levels.length - 1);
  const level = levels[i];
  return level ? { level, past: place - i } : null;
}

function placeOf(levels: Level[], { level, past }: Spot): number {
  const same = levels.findIndex((l) => l.id === level.id);
  if (same >= 0) return same + past;
  const next = levels.findIndex((l) => l.price < level.price); // 그 가격이 단계 사이의 틈이 되어 사라졌다
  return (next < 0 ? levels.length - 1 : next) + past;
}

export interface View {
  /** 목록의 앞과 뒤에 비워 둘 줄 수 */
  before: number;
  after: number;
  /** 목록의 맨 위에 놓을 줄. 앞의 빈 줄부터 세고, 줄의 중간일 수도 있다 */
  place: number;
  /** 더 내릴 수 없는 자리 */
  last: number;
}

/**
 * 목록의 어디를 보일지. held 가 없으면 매도와 매수가 만나는 곳을 가운데에 둔다. 상한가나 하한가에 가까우면 거기서 멈춘다.
 * 그렇게 따라가다가도 키보드의 초점이 있는 줄(focus)은 밖으로 내보내지 않는다. 없으면 -1 이다.
 * 폭을 모르는 날에는 한쪽 호가가 모자라도 가운데가 움직이지 않게 빈 줄로 채운다.
 */
export function viewOf({ upper, levels, middle }: Ladder, each: number, held: Spot | null, focus = -1): View {
  const before = upper ? 0 : Math.max(0, each - middle);
  const after = Math.max(0, each + (upper ? each : middle) - levels.length);
  const last = before + levels.length + after - 2 * each;
  const center = focus < 0 ? middle - each : clamp(middle - each, focus + 1 - 2 * each, focus);
  const place = before + (held ? placeOf(levels, held) : center);
  return { before, after, place: clamp(place, 0, last), last };
}

// ---- 표시 --------------------------------------------------------------------

export interface Signs {
  /** 지금 가격 */
  now: number | null;
  /** 그 가격의 줄에 적을 말: "고가", "저가" */
  sign: (price: number) => string | null;
  /** 보이는 줄에 없어서 값을 따로 적어야 하는 것 */
  away: { now: number | null; high: number | null; low: number | null };
}

/**
 * 호가창에 표시할 지금 가격, 고가, 저가. 보이는 줄(seen)에 그 가격이 있으면 그 줄에, 없으면 값을 따로 적는다.
 * 장이 열리기 전에는 시세의 고가와 저가가 지난 거래일의 것이므로 적지 않는다.
 */
export function signs(book: Book, quote: Pick<Quote, 'price' | 'high' | 'low'>, seen: Level[]): Signs {
  const now = nowOf(book, quote);
  const [top, bottom] = book.session === 'pre' ? [null, null] : [quote.high, quote.low];
  const prices = new Set<number | null>(seen.map((l) => l.price));
  const away = (value: number | null) => (prices.has(value) ? null : value);
  return {
    now,
    sign: (at) => [at === top && '고가', at === bottom && '저가'].filter(Boolean).join('·') || null,
    away: { now: away(now), high: away(top), low: away(bottom) },
  };
}

/** 그 줄들에서 cell 열이 비어 있는지. 잔량은 저마다의 쪽에 적고, 고가와 저가의 표시는 그 반대쪽에 적는다 */
export const isFree = (levels: Level[], cell: Side, sign: Signs['sign']): boolean =>
  levels.every((l) => (l.side === cell ? l.quantity === null : !sign(l.price)));
