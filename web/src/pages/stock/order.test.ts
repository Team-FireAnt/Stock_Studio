import { describe, expect, it } from 'vitest';
import type { Account, Constitution, Order, Position } from '../../api/types';
import {
  aimAt, aimOf, cashToOrder, closedWhy, feeOf, fitPrice, holdingOf, isReached, outOfReach, roomsToBuy, sharesFor,
  sharesPaid, tightest, tradedToday, triggerOf, worstPrice, type Room,
} from './order';

const free = { upper: null, lower: null };

describe('수수료', () => {
  it('원 미만은 버린다', () => {
    expect(feeOf(1_233_000)).toBe(184); // 184.95
    expect(feeOf(6_666)).toBe(0); // 0.9999
    expect(feeOf(20_000)).toBe(3);
  });
});

describe('시장가의 가장 불리한 가격', () => {
  it('1% 안쪽의 호가에 맞춘다', () => {
    expect(worstPrice('buy', 1_233_000, free)).toBe(1_245_000); // 1,245,330
    expect(worstPrice('sell', 1_233_000, free)).toBe(1_221_000); // 1,220,670 이상
  });
  it('가격대가 바뀌면 바뀐 쪽의 호가 단위를 쓴다', () => {
    expect(worstPrice('buy', 199_500, free)).toBe(201_000); // 201,495 는 500원 단위
    expect(worstPrice('sell', 200_500, free)).toBe(198_500); // 198,495 는 100원 단위
  });
  it('딱 떨어지는 값에서 한 호가 밀리지 않는다', () => {
    expect(worstPrice('buy', 100_000, free)).toBe(101_000);
    expect(worstPrice('sell', 100_000, free)).toBe(99_000);
  });
  it('상한가와 하한가를 넘지 않는다', () => {
    expect(worstPrice('buy', 13_000, { upper: 13_000, lower: 7_000 })).toBe(13_000);
    expect(worstPrice('sell', 7_000, { upper: 13_000, lower: 7_000 })).toBe(7_000);
  });
});

describe('조건 가격', () => {
  it('지금 가격보다 높으면 오르기를, 낮으면 내리기를 기다린다', () => {
    expect(aimOf(1_020_000, 1_000_000)).toEqual({ when: 'above', away: expect.closeTo(2) });
    expect(aimOf(985_000, 1_000_000)).toEqual({ when: 'below', away: expect.closeTo(1.5) });
  });
  it('같거나 지금 가격을 모르면 방향이 없다', () => {
    expect(aimOf(1_000_000, 1_000_000)).toBeNull();
    expect(aimOf(1_000_000, 0)).toBeNull();
  });
  it('적은 뒤에 시세가 지나가도 방향은 적을 때 그대로다', () => {
    const none = { trigger: null, when: null };
    const stop = aimAt(98_000, 100_000, none);
    expect(stop).toEqual({ trigger: 98_000, when: 'below' });
    expect(aimAt(98_000, 97_500, stop)).toEqual(stop); // 칸을 떠나면서 같은 값을 다시 적는다
    expect(triggerOf(98_000, stop.when, 97_500)).toEqual({ price: 98_000, when: 'below' });
    expect(isReached({ price: 98_000, when: 'below' }, 97_500)).toBe(true); // 뒤집히지 않고, 이미 맞은 조건이라 바로 나간다
    expect(aimAt(97_000, 97_500, stop).when).toBe('below');
    expect(aimAt(99_000, 97_500, stop).when).toBe('above'); // 가격을 고치면 그때의 시세로 다시 정한다
    expect(aimAt(null, 97_500, stop)).toEqual(none);
  });
  it('오늘 거래된 적이 없으면 화면의 가격이 있어도 방향을 정하지 않는다', () => {
    const [eve, before, after] = ['2026-12-24T15:30', '2026-12-28T09:00:30', '2026-12-28T09:01'].map((s) => Date.parse(`${s}+09:00`) / 1000);
    expect(tradedToday({ price: 160_000, t: null }, before)).toBe(0);
    expect(tradedToday({ price: 160_000, t: eve! }, before)).toBe(0); // 지난 거래일의 종가다
    expect(tradedToday({ price: 163_000, t: after! }, after)).toBe(163_000);
    expect(tradedToday({ price: 163_000, t: after! }, undefined)).toBe(0);
    const typed = aimAt(161_000, 0, { trigger: null, when: null });
    expect(typed.when).toBeNull();
    expect(triggerOf(161_000, typed.when, 163_000)?.when).toBe('below'); // 전일 종가로 정했으면 above 였다
    expect(triggerOf(161_000, typed.when, 0)).toBeNull(); // 화면이 첫 가격을 받기 전이다. 아무 방향으로나 보내지 않는다
  });
  it('적을 때 지금 가격과 같았으면 보낼 때 정한다', () => {
    const same = aimAt(100_000, 100_000, { trigger: null, when: null });
    expect(same.when).toBeNull();
    expect(triggerOf(100_000, same.when, 100_000)).toEqual({ price: 100_000, when: 'above' });
    expect(triggerOf(100_000, same.when, 100_500)?.when).toBe('below');
    expect(isReached({ price: 100_000, when: 'above' }, 100_000)).toBe(true);
    expect(isReached({ price: 100_000, when: 'above' }, 99_900)).toBe(false);
    expect(isReached({ price: 100_000, when: 'above' }, 0)).toBe(false); // 지금 가격을 모른다
  });
});

describe('주문할 수 있는 가격', () => {
  it('가장 가까운 호가에 맞추고 상한가와 하한가를 넘지 않는다', () => {
    const day = { upper: 1_526_000, lower: 822_000 };
    expect(fitPrice(1_174_400, day)).toBe(1_174_000);
    expect(fitPrice(9_000_000, day)).toBe(1_526_000);
    expect(fitPrice(1, day)).toBe(822_000);
    expect(fitPrice(50_049, free)).toBe(50_000);
  });
});

describe('금액으로 정하는 수량', () => {
  it('그 금액으로 살 수 있는 만큼이다. 한 주 값보다 적으면 없다', () => {
    expect(sharesPaid(500_000, 156_000)).toBe(3); // 468,000원
    expect(sharesPaid(468_000, 156_000)).toBe(3);
    expect(sharesPaid(467_999, 156_000)).toBe(2);
    expect(sharesPaid(155_999, 156_000)).toBeNull();
    expect(sharesPaid(500_000, 0)).toBeNull();
  });
});

describe('조건이 맞아도 바로 체결되지 않는 지정가', () => {
  const limits = { upper: 234_000, lower: 126_000 };
  it('판다면 조건보다 비싼 값, 산다면 조건보다 싼 값이다', () => {
    expect(outOfReach('sell', 180_000, 180_200, limits)).toBe(true); // 내리면 팔려는데 값은 내리기 전 그대로다
    expect(outOfReach('sell', 180_000, 180_000, limits)).toBe(false);
    expect(outOfReach('sell', 180_000, 178_000, limits)).toBe(false);
    expect(outOfReach('buy', 182_000, 180_200, limits)).toBe(true);
    expect(outOfReach('buy', 182_000, 183_000, limits)).toBe(false);
  });
  it('185,000 을 치는 도중의 18,500 은 아직 가격이 아니다', () => {
    expect(outOfReach('sell', 18_500, 180_200, limits)).toBe(false);
    expect(outOfReach('buy', 180_000, 17_900, limits)).toBe(false);
  });
});

/** 보고 있는 종목 */
const HYNIX = { symbol: '000660', price: 100_000 };
const position = (more: Partial<Position>): Position => ({
  symbol: '000660', name: 'SK하이닉스', quantity: 1, avg_price: 1_000_000, price: 1_000_000, value: 997_850,
  pnl: 0, pnl_pct: 0, run_id: null, run_name: '', opened_at: 0, ...more,
});
const account = (more: Partial<Account> = {}): Account => ({
  initial: 10_000_000, cash: 10_000_000, value: 0, equity: 10_000_000, pnl: 0, pnl_pct: 0,
  day_pnl: 0, day_pnl_pct: 0, day_buy: 0, positions: [], ...more,
});
const order = (more: Partial<Order>): Order => ({
  id: 1, run_id: null, t: 0, symbol: '000660', name: 'SK하이닉스', side: 'buy', origin: 'manual', limit_price: 100_000,
  quantity: 10, filled: 0, avg_price: null, signal_price: null, status: 'open', note: '', line: null, fills: [], fee: 0, tax: 0,
  pnl: null, pnl_pct: null, trigger: null, ...more,
});
type RuleId = Constitution['rules'][number]['id'];
type Rules = Partial<Record<RuleId, number>>;
const RULES: Rules = { daily_buy_limit: 5_000_000, max_order_amount: 2_000_000, max_weight_pct: 30 };
const law = (more: Rules = {}): Constitution => ({
  rules: Object.entries({ ...RULES, ...more }).map(([id, value]) => ({
    id: id as RuleId, label: '', effect: '', unit: '원', value, pending: null, used: null,
  })),
  pending_from: null, halted: false, halted_note: '',
});
const left = (rooms: Room[]) => Object.fromEntries(rooms.map((r) => [r.id, r.left]));

describe('살 수 있는 금액', () => {
  it('아무것도 사지 않았으면 한도가 그대로 남아 있다', () => {
    expect(left(roomsToBuy(account(), law(), [], HYNIX))).toEqual({
      loss: Infinity, order: 2_000_000, day: 5_000_000, weight: 3_000_000, cash: 10_000_000,
    });
  });
  it('걸어 둔 매수 주문도 산 것으로 친다. 비중은 이 종목의 주문만 센다', () => {
    const orders = [
      order({ id: 1, filled: 4 }), // 남은 60만원
      order({ id: 2, symbol: '005930', limit_price: 50_000, quantity: 8 }), // 40만원
      order({ id: 3, status: 'cancelled' }), order({ id: 4, side: 'sell' }),
    ];
    const at = account({ cash: 9_000_000, day_buy: 400_000, positions: [position({ price: 100_000, quantity: 4 })] });
    expect(left(roomsToBuy(at, law(), orders, HYNIX))).toEqual({
      loss: Infinity, order: 2_000_000, day: 5_000_000 - 400_000 - 1_000_000, weight: 3_000_000 - 400_000 - 600_000,
      cash: 9_000_000 - 1_000_000 - 150,
    });
  });
  it('조건을 기다리는 주문은 돈을 묶지 않고, 조건이 맞아 나간 뒤부터 센다', () => {
    const when = { price: 110_000, when: 'above' } as const;
    const orders = [
      order({ id: 1, trigger: { ...when, t: null } }), order({ id: 2, limit_price: null, trigger: { ...when, t: null } }),
    ];
    expect(roomsToBuy(account(), law(), orders, HYNIX)).toEqual(roomsToBuy(account(), law(), [], HYNIX));
    const sent = [order({ trigger: { ...when, t: 5 } })]; // 100만원과 수수료 150원
    expect(cashToOrder(account(), sent)).toBe(8_999_850);
    expect(left(roomsToBuy(account(), law(), sent, HYNIX))).toMatchObject({ day: 4_000_000, weight: 2_000_000 });
  });
  it('시장가로 사는 주문은 지금 가격보다 1% 비싼 값까지 쓸 수 있다고 어림한다', () => {
    // 100,000원 × 1.01 = 101,000원, 남은 6주면 606,000원과 수수료 90원
    const market = [order({ limit_price: null, filled: 4 })];
    expect(left(roomsToBuy(account(), law(), market, HYNIX))).toMatchObject({
      day: 5_000_000 - 606_000, weight: 3_000_000 - 606_000, cash: 10_000_000 - 606_000 - 90,
    });
    // 다른 화면에서는 갖고 있는 종목의 가격으로 안다
    const bought = account({ positions: [position({ price: 100_000, quantity: 4 })] });
    expect(cashToOrder(bought, market)).toBe(10_000_000 - 606_000 - 90);
  });
  it('이미 넘었으면 0 이다', () => {
    const rooms = roomsToBuy(account({ day_buy: 7_000_000 }), law(), [], HYNIX);
    expect(left(rooms).day).toBe(0);
  });
});

describe('하루 손실 한도', () => {
  const lossAt = (day_pnl: number, halted = false) => {
    const rooms = roomsToBuy(account({ day_pnl }), { ...law({ daily_loss_limit: 100_000 }), halted }, [], HYNIX);
    return { ...rooms[0], most: tightest(rooms, 100_000)?.shares };
  };
  it('닿기 전에는 살 수 있는 수량을 줄이지 않는다. 번 날에는 잃은 금액이 0 이다', () => {
    expect(lossAt(-99_999)).toMatchObject({ id: 'loss', used: 99_999, most: 20 });
    expect(lossAt(5_000)).toMatchObject({ used: 0, most: 20 });
  });
  it('한 번 닿으면 손실이 줄어도 오늘은 더 살 수 없다', () => {
    expect(lossAt(-100_000).most).toBe(0);
    expect(lossAt(-10, true).most).toBe(0);
  });
});

describe('살 수 있는 수량', () => {
  it('현금으로는 수수료까지 낼 수 있어야 한다', () => {
    expect(sharesFor({ id: 'cash', left: 1_000_000 }, 100_000)).toBe(9); // 10주면 수수료 150원이 모자란다
    expect(sharesFor({ id: 'cash', left: 1_000_150 }, 100_000)).toBe(10);
    expect(sharesFor({ id: 'order', left: 1_000_000 }, 100_000)).toBe(10);
  });
  it('가장 먼저 걸리는 규칙을 알려 준다. 같으면 서버가 먼저 따지는 것이다', () => {
    const rooms = roomsToBuy(account(), law(), [], HYNIX);
    expect(tightest(rooms, 1_233_000)).toMatchObject({ shares: 1, room: { id: 'order' } });
    expect(tightest(rooms.map((r) => ({ ...r, left: 100 })), 1_000)).toMatchObject({ shares: 0, room: { id: 'loss' } });
    const spent = roomsToBuy(account({ day_buy: 4_900_000 }), law(), [], HYNIX);
    expect(tightest(spent, 60_000)).toMatchObject({ shares: 1, room: { id: 'day' } });
  });
});

describe('가진 수량', () => {
  it('손으로 산 것과 전략이 산 것을 더하고, 내놓은 수량을 뺀다', () => {
    const at = account({
      positions: [
        position({ quantity: 3, avg_price: 100 }), position({ quantity: 1, avg_price: 200, run_id: 5 }),
        position({ symbol: '005930', quantity: 9 }),
      ],
    });
    const orders = [
      order({ side: 'sell', quantity: 3, filled: 1 }), order({ side: 'sell', symbol: '005930', quantity: 9 }),
    ];
    expect(holdingOf(at, orders, '000660')).toEqual({ quantity: 4, free: 2, average: 125 });
  });
  it('조건을 기다리는 매도는 주식을 묶지 않아서, 같은 주식에 익절과 손절을 함께 걸 수 있다', () => {
    const at = account({ positions: [position({ quantity: 3 })] });
    const stop = order({ side: 'sell', quantity: 3, trigger: { price: 90_000, when: 'below', t: null } });
    expect(holdingOf(at, [stop], '000660').free).toBe(3);
    expect(holdingOf(at, [{ ...stop, trigger: { price: 90_000, when: 'below', t: 7 } }], '000660').free).toBe(0);
  });
  it('없으면 평균도 없다', () => {
    expect(holdingOf(account(), [], '000660')).toEqual({ quantity: 0, free: 0, average: null });
  });
});

it('정규장에만 주문을 받는다', () => {
  expect(closedWhy('regular')).toBeNull();
  for (const phase of ['pre', 'nxt_pre', 'auction', 'break', 'after', 'closed', 'holiday'] as const) {
    expect(closedWhy(phase)).toMatch(/요\.$/);
  }
});
