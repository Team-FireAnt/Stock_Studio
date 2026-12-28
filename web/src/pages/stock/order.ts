import type { Account, Constitution, Epoch, Order, Phase, Side, StockDetail, Trigger } from '../../api/types';
import { tickSize, toTick } from '../../chart/scale';
import { dayOf } from '../../chart/time';
import { share } from '../../format';
import { awaiting } from '../../parts/orders';
import { clamp } from '../../ui/number';

/**
 * 주문 창에 적는 안내 계산. 주문을 받을지 막을지는 서버가 정하고, 여기서는 같은 규칙으로 미리 알려 주기만 한다.
 * 수수료는 Demo 브랜치의 demo/server/app/engine/account.py, 한도는 같은 폴더의 constitution.py 와 같은 셈이다.
 */
const MILLION = 1_000_000;
/** 수수료 0.015% */
const FEE = 150;
/** 시장가 주문은 지금 가격보다 1% 불리한 데까지만 체결된다 */
const SLIP = 0.01;

export const feeOf = (amount: number) => Math.floor((amount * FEE) / MILLION);

/** 가격을 정하는 방법. 지정가와 시장가 */
export type PriceKind = 'limit' | 'market';
/** 그날의 상한가와 하한가. 모르면 null */
export interface DayLimits {
  upper: number | null;
  lower: number | null;
}

/** 시장가 주문이 체결될 수 있는 가장 불리한 가격. 서버는 이 가격으로 한도를 따진다 */
export function worstPrice(side: Side, price: number, limits: DayLimits): number {
  if (side === 'buy') {
    const most = Math.floor(price * (1 + SLIP) + 1e-6);
    return Math.min(most - (most % tickSize(most)), limits.upper ?? Infinity);
  }
  const least = Math.ceil(price * (1 - SLIP) - 1e-6);
  return Math.max(Math.ceil(least / tickSize(least)) * tickSize(least), limits.lower ?? 0);
}

/** 상한가와 하한가 사이에서 가장 가까운 호가 */
export const fitPrice = (price: number, { upper, lower }: DayLimits) =>
  toTick(clamp(price, lower ?? 1, upper ?? undefined));

/**
 * 오늘 마지막으로 거래된 가격. 아직 없으면 0 이고, 그동안 화면의 가격은 지난 거래일의 종가다. 조건의 방향은 오늘 거래된
 * 가격으로만 정한다. 높게 열릴 날에 어제의 종가로 정하면 "내리면 사기"로 건 조건이 "오르면 사기"가 된다.
 */
export const tradedToday = ({ price, t }: Pick<StockDetail, 'price' | 't'>, now: Epoch | undefined): number =>
  (t !== null && now !== undefined && dayOf(t) === dayOf(now) && price) || 0;

/** 조건 가격이 지금 가격의 어느 쪽에 얼마나(%) 떨어져 있는지. 같거나 지금 가격을 모르면 null */
export function aimOf(trigger: number, now: number): { when: Trigger['when']; away: number } | null {
  if (!now || trigger === now) return null;
  return { when: trigger > now ? 'above' : 'below', away: Math.abs(trigger / now - 1) * 100 };
}

/** 적고 있는 조건. when 은 가격을 적을 때 정한 방향이다. 그때 지금 가격과 같았거나 지금 가격을 몰랐으면 null */
export interface Aim {
  trigger: number | null;
  when: Trigger['when'] | null;
}

/**
 * 조건 가격을 새로 적으면 방향도 그때 정한다. 주문하기 전에 시세가 그 가격을 지나가도 방향은 그대로 둔다.
 * 지금 가격을 따라 뒤집으면 "내리면 팔기"가 "오르면 팔기"가 되어, 손절로 건 주문이 떨어지는 동안 나가지 않는다.
 */
export const aimAt = (price: number | null, now: number, was: Aim): Aim => ({
  trigger: price,
  when: price === was.trigger ? was.when : price === null ? null : (aimOf(price, now)?.when ?? null),
});

/** 오늘 거래된 가격을 아직 몰라서 조건의 방향을 정하지 못할 때의 말. 서버가 거절할 때의 말과 같다 */
export const UNPRICED = '오늘 첫 거래를 아직 받지 못해서 조건을 걸 수 없어요. 잠시 뒤에 다시 걸어 주세요.';

/**
 * 보낼 조건. 가격을 적을 때 방향이 없었으면 지금 가격으로 정한다. 지금 가격도 모르면 null 이고, 그때는 보내지 않는다.
 * 9시 1분에는 서버가 첫 가격을 화면보다 먼저 안다. 그 사이에 아무 방향으로나 보내면 손절로 건 주문이 바로 나간다.
 */
export function triggerOf(price: number, when: Aim['when'], now: number): Trigger | null {
  const to = when ?? aimOf(price, now)?.when ?? (now ? 'above' : null);
  return to && { price, when: to };
}

/** 조건이 이미 맞았는지. 이런 조건은 걸자마자 나간다 */
export const isReached = ({ price, when }: Trigger, now: number) =>
  now > 0 && (when === 'above' ? now >= price : now <= price);

/** 조건 가격까지 남은 폭. 한 호가가 0.05%일 때도 있어서, 0.0% 라고 적지 않게 자릿수를 늘린다 */
export const awayText = (away: number) => share(away, away < 1 ? 2 : 1);

/**
 * 조건이 맞은 순간의 가격으로는 체결되지 않는 지정가인지. 내리면 팔려고 하면서 더 비싼 값을 적어 두면, 가격이 거기까지
 * 되돌아올 때까지 팔리지 않는다. 숫자를 치는 도중의 아주 작은 가격은 세지 않는다.
 */
export const outOfReach = (side: Side, trigger: number, limit: number, { lower }: DayLimits) =>
  Math.min(trigger, limit) >= (lower ?? 1) && (side === 'sell' ? limit > trigger : limit < trigger);

/** 이 금액으로 몇 주를 살 수 있는지. 한 주 값보다 적으면 null */
export const sharesPaid = (amount: number, price: number) => (price > 0 && Math.floor(amount / price)) || null;

/** 매수 주문 하나에 쓸 수 있는 금액을 정하는 것 하나 */
export interface Room {
  id: 'loss' | 'order' | 'day' | 'weight' | 'cash';
  /** 남은 금액(원). 0 보다 작아지지 않는다 */
  left: number;
  /** 정한 한도와 지금까지 쓴 금액(원). 현금에는 한도가 없다 */
  limit?: number;
  used?: number;
}

/** 시장에 나가 있는 한쪽의 주문. 조건을 기다리는 주문은 아직 돈도 주식도 묶지 않는다 */
const sent = (orders: readonly Order[], side: Side) =>
  orders.filter((o) => o.side === side && o.status === 'open' && !awaiting(o));

/** 지금 가격을 아는 종목들. 보고 있는 종목은 갖고 있지 않아도 안다 */
type Known = Pick<Order, 'symbol'> & { price: number | null };

/**
 * 아직 체결되지 않은 매수 주문의 금액. 서버도 다 산 것으로 치고 한도를 따진다. 시장가는 서버가 잡아 둔 가격을 보내지 않아서
 * 지금 가격으로 어림한다. 가격을 모르는 종목이면 빠지지만, 시장가는 몇 초면 체결되고 그 뒤에는 보유 종목이라 가격을 안다.
 */
const waiting = (orders: readonly Order[], known: readonly Known[]) =>
  sent(orders, 'buy').reduce((sum, o) => {
    const now = known.find((k) => k.symbol === o.symbol)?.price ?? 0;
    return sum + (o.limit_price ?? worstPrice('buy', now, { upper: null, lower: null })) * (o.quantity - o.filled);
  }, 0);

/** 주문 가능 금액. 현금에서 나가 있는 매수 주문이 쓸 돈을 뺀다. looking 은 보고 있는 종목이다 */
export function cashToOrder({ cash, positions }: Account, orders: readonly Order[], looking: Known[] = []): number {
  const open = waiting(orders, [...looking, ...positions]);
  return Math.max(0, cash - open - feeOf(open));
}

/** 거래 헌법과 현금이 남겨 둔 자리. 서버가 따지는 순서대로 준다 */
export function roomsToBuy(account: Account, law: Constitution, orders: readonly Order[], stock: Known): Room[] {
  const { symbol } = stock;
  const known = [stock, ...account.positions];
  const rule = (id: Constitution['rules'][number]['id']) => law.rules.find((r) => r.id === id)?.value ?? Infinity;
  const mine = orders.filter((o) => o.symbol === symbol);
  const held = account.positions.filter((p) => p.symbol === symbol).reduce((sum, p) => sum + p.price * p.quantity, 0);
  const limited = (id: Room['id'], limit: number, used: number, left = Math.max(0, limit - used)): Room =>
    ({ id, limit, used, left });
  const open = waiting(orders, known);
  const lost = Math.max(0, -account.day_pnl);
  const lossLimit = rule('daily_loss_limit');
  return [
    // 손실은 닿기 전까지 주문 금액을 줄이지 않는다. 한 번 닿으면 손실이 줄어도 오늘은 더 살 수 없다
    limited('loss', lossLimit, lost, law.halted || lost >= lossLimit ? 0 : Infinity),
    limited('order', rule('max_order_amount'), 0),
    limited('day', rule('daily_buy_limit'), account.day_buy + open),
    limited('weight', Math.floor((rule('max_weight_pct') * account.equity) / 100), held + waiting(mine, known)),
    { id: 'cash', left: cashToOrder(account, orders, [stock]) },
  ];
}

/** 이 가격에 몇 주까지 살 수 있는지. 현금에서는 수수료도 나간다 */
export function sharesFor(room: Room, price: number): number {
  if (price <= 0) return 0;
  let shares = Math.floor(room.left / price);
  if (room.id === 'cash') while (shares > 0 && shares * price + feeOf(shares * price) > room.left) shares -= 1;
  return shares;
}

/** 가장 먼저 걸리는 것과 그때까지 살 수 있는 수량 */
export function tightest(rooms: readonly Room[], price: number): { room: Room; shares: number } | null {
  let found: { room: Room; shares: number } | null = null;
  for (const room of rooms) {
    const shares = sharesFor(room, price);
    if (!found || shares < found.shares) found = { room, shares };
  }
  return found;
}

/** 한 주도 살 수 없을 때의 까닭. 가장 먼저 걸린 것마다 다르다 */
export const NO_ROOM: Record<Room['id'], string> = {
  loss: '오늘은 더 살 수 없어요',
  order: '한 주 값이 한 건 한도를 넘어요',
  day: '오늘 남은 한도가 모자라요',
  weight: '이 종목의 남은 한도가 모자라요',
  cash: '주문 가능 금액이 모자라요',
};

/** 이 종목을 몇 주 갖고 있고, 그 가운데 팔려고 내놓지 않은 것이 몇 주인지. 전략이 산 것도 손으로 팔 수 있다 */
export function holdingOf(account: Account, orders: readonly Order[], symbol: string) {
  const mine = account.positions.filter((p) => p.symbol === symbol);
  const quantity = mine.reduce((n, p) => n + p.quantity, 0);
  const paid = mine.reduce((sum, p) => sum + p.avg_price * p.quantity, 0);
  const selling = sent(orders, 'sell')
    .filter((o) => o.symbol === symbol)
    .reduce((n, o) => n + o.quantity - o.filled, 0);
  return { quantity, free: Math.max(0, quantity - selling), average: quantity ? paid / quantity : null };
}

/** 주문을 받지 않는 시간이면 그 까닭. 받는 시간이면 null */
export function closedWhy(phase: Phase): string | null {
  switch (phase) {
    case 'regular':
      return null;
    case 'pre':
    case 'nxt_pre':
      return '정규장이 열리는 09:00부터 주문할 수 있어요.';
    case 'auction':
      return '15:20부터는 종가 동시호가라 주문을 받지 않아요.';
    case 'holiday':
      return '오늘은 장이 쉬는 날이에요. 다음 거래일 09:00부터 주문할 수 있어요.';
    default:
      return '정규장이 끝났어요. 주문은 09:00부터 15:20까지 받아요.';
  }
}
