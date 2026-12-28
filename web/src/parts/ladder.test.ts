import { describe, expect, it } from 'vitest';
import type { Book, Quote } from '../api/types';
import { END, fitRows, isFree, ladder, signs, spotAt, viewOf, type Level } from './ladder';

const book = (asks: Book['asks'], bids: Book['bids'], more: Partial<Book> = {}): Book => ({
  symbol: '000660', t: 0, asks, bids, total_ask: 0, total_bid: 0, session: 'regular', price: null, base: null, ...more,
});
const day = (upper_limit: number | null, lower_limit: number | null, price: number | null = null) => ({ price, upper_limit, lower_limit });
const prices = (levels: Level[]) => levels.map((l) => l.price);
const quantities = (levels: Level[]) => levels.map((l) => l.quantity);

describe('상한가부터 하한가까지의 줄', () => {
  it('열 단계의 바깥은 상한가와 하한가 바로 앞까지 한 호가씩 잇는다', () => {
    const { upper, lower, levels, middle } = ladder(book([[101, 5], [102, 6]], [[100, 8], [99, 9]]), day(106, 95));
    expect(prices(levels)).toEqual([105, 104, 103, 102, 101, 100, 99, 98, 97, 96]);
    expect(quantities(levels)).toEqual([null, null, null, 6, 5, 8, 9, null, null, null]);
    expect(levels.map((l) => l.side)).toEqual([...Array(5).fill('ask'), ...Array(5).fill('bid')]);
    expect(middle).toBe(5);
    expect(upper).toMatchObject({ price: 106, side: 'ask', quantity: null });
    expect(lower).toMatchObject({ price: 95, side: 'bid', quantity: null });
  });

  it('받은 단계 사이가 벌어져 있으면 그 사이의 호가는 넣지 않는다', () => {
    const { levels, middle } = ladder(book([[101, 5], [110, 6]], [[97, 8], [90, 9]]), day(113, 88));
    expect(prices(levels)).toEqual([112, 111, 110, 101, 97, 90, 89]);
    expect(middle).toBe(4);
  });

  it.each([
    [2_010, 1_997, [2_005, 2_000, 1_999, 1_998]],
    [5_010, 4_990, [5_000, 4_995]],
    [20_100, 19_980, [20_050, 20_000, 19_990]],
    [50_200, 49_900, [50_100, 50_000, 49_950]],
    [201_000, 199_800, [200_500, 200_000, 199_900]],
    [502_000, 499_000, [501_000, 500_000, 499_500]],
  ])('호가 단위가 바뀌는 가격을 지나도 이어진다 (%d~%d)', (upper, lower, between) => {
    const at = between[1]!;
    expect(prices(ladder(book([], [[at, 1]]), day(upper, lower)).levels)).toEqual(between);
  });

  it('호가 단위가 하나인 종목과 가운데에서 바뀌는 종목의 줄 수', () => {
    // (1,300,000 - 700,000) / 1,000 = 600 칸. 200,000 위로는 500원씩 120칸, 아래로는 100원씩 600칸. 두 끝은 뺀다
    expect(ladder(book([[1_001_000, 1]], [[1_000_000, 1]]), day(1_300_000, 700_000)).levels).toHaveLength(599);
    expect(ladder(book([[200_500, 1]], [[200_000, 1]]), day(260_000, 140_000)).levels).toHaveLength(719);
  });

  it('상한가나 하한가에 걸린 주문은 그 줄에 적는다', () => {
    const { upper, levels } = ladder(book([[1_299, 2], [1_300, 50]], [[1_298, 1]]), day(1_300, 700));
    expect(upper).toMatchObject({ price: 1_300, side: 'ask', quantity: 50, size: 1 });
    expect(prices(levels).slice(0, 3)).toEqual([1_299, 1_298, 1_297]);
  });

  it('상한가에서 거래되면 매도가 없고, 사려는 주문이 상한가의 줄부터 놓인다', () => {
    const { upper, levels, middle } = ladder(book([], [[1_300, 7], [1_299, 3]]), day(1_300, 700, 1_300));
    expect(upper).toMatchObject({ price: 1_300, side: 'bid', quantity: 7 });
    expect(levels[0]).toMatchObject({ price: 1_299, side: 'bid', quantity: 3 });
    expect([levels.length, middle]).toEqual([599, 0]);
  });

  it('하한가에서 거래되면 매수가 없고, 팔려는 주문이 하한가의 줄까지 놓인다', () => {
    const { lower, levels, middle } = ladder(book([[700, 9], [701, 4]], []), day(1_300, 700, 700));
    expect(lower).toMatchObject({ price: 700, side: 'ask', quantity: 9 });
    expect(levels.at(-1)).toMatchObject({ price: 701, side: 'ask', quantity: 4 });
    expect(middle).toBe(levels.length);
  });

  it('주문이 하나도 없으면 지금 가격까지가 매수다', () => {
    const { levels, middle } = ladder(book([], []), day(104, 98, 101));
    expect(levels.map((l) => [l.price, l.side])).toEqual([[103, 'ask'], [102, 'ask'], [101, 'bid'], [100, 'bid'], [99, 'bid']]);
    expect(middle).toBe(2);
  });

  it('폭을 모르거나 호가가 그 밖에 있으면 받은 단계만 있다', () => {
    const taken = book([[101, 5], [103, 6]], [[100, 8]]);
    for (const limits of [day(null, null), day(102, 90), day(110, 101)]) {
      const { upper, lower, levels, middle } = ladder(taken, limits);
      expect([upper, lower, prices(levels), middle]).toEqual([null, null, [103, 101, 100], 2]);
    }
  });

  it('폭도 호가도 모르면 지금 가격의 위아래로 쉰 줄씩 있다', () => {
    const { upper, lower, levels, middle } = ladder(book([], []), day(null, null, 200_250)); // 중간가로 체결된 가격
    expect([upper, lower, levels.length, middle]).toEqual([null, null, 101, 51]);
    expect(prices(levels).slice(49, 53)).toEqual([201_000, 200_500, 200_000, 199_900]);
    expect([levels[0]?.price, levels.at(-1)?.price]).toEqual([225_500, 195_100]);
    expect(viewOf(ladder(book([], []), day(null, null, 200_250)), 5, null)).toEqual({ before: 0, after: 0, place: 46, last: 91 });
    expect(prices(ladder(book([], []), day(null, null, 3)).levels).slice(-3)).toEqual([3, 2, 1]);
    expect(ladder(book([], []), day(null, null)).levels).toEqual([]);
  });

  it('장이 열리기 전에는 시세에 남은 지난 거래일의 것이 아니라 호가와 함께 온 상한가와 하한가를 쓴다', () => {
    const base = { prev_close: 100, upper_limit: 103, lower_limit: 98 };
    const { upper, lower, levels } = ladder(book([[101, 5]], [[100, 8]], { session: 'pre', base }), day(140, 60));
    expect([upper?.price, ...prices(levels), lower?.price]).toEqual([103, 102, 101, 100, 99, 98]);
  });

  it('막대의 크기는 가장 많은 잔량을 1 로 본다', () => {
    const { levels } = ladder(book([[101, 50], [102, 25]], [[100, 100], [99, 0]]), day(null, null));
    expect(levels.map((l) => l.size)).toEqual([0.25, 0.5, 1, 0]);
  });

  it('같은 가격이 매도와 매수에 다 있어도 줄의 이름은 서로 다르다', () => {
    const { levels } = ladder(book([[101, 5], [102, 6]], [[102, 1], [101, 2], [100, 3]]), day(104, 98));
    expect(prices(levels)).toEqual([103, 102, 101, 102, 101, 100, 99]);
    expect(new Set(levels.map((l) => l.id)).size).toBe(7);
  });
});

describe('줄의 높이와 수', () => {
  it.each([
    [592, 10, 2, { row: 24, each: 10 }], // (592 - 52) / 22 = 24.5
    [592, 10, 0, { row: 27, each: 10 }], // 540 / 20
    [318, 5, 2, { row: 22, each: 5 }], // 266 / 12 = 22.2
    [1_000, 10, 2, { row: 29, each: 15 }], // 열 줄씩이면 43px 이라, 30px 을 넘지 않을 만큼 줄을 늘린다. 948 / 32 = 29.6
    [200, 10, 2, { row: 24, each: 2 }], // 열 줄씩이면 6px 이라, 20px 이 되도록 줄을 줄인다. 148 / 6 = 24.7
    [40, 10, 2, { row: 20, each: 1 }],
  ])('높이 %d, 위아래 %d줄, 고정 %d줄', (height, rows, fixed, expected) => expect(fitRows(height, rows, fixed)).toEqual(expected));

  it('어떤 높이에서도 20~30px 의 정수이고, 넘치거나 한 줄 넘게 남지 않는다', () => {
    for (const rows of [5, 10]) for (const fixed of [0, 2]) for (let height = 132; height <= 1_100; height += 0.5) {
      const { row, each } = fitRows(height, rows, fixed);
      const lines = 2 * each + fixed;
      const left = height - 2 * END - lines * row;
      expect(Number.isInteger(row) && row >= 20 && row <= 30, `${height}`).toBe(true);
      expect(left >= 0 && left < Math.max(lines, 30), `${height} 남음 ${left}`).toBe(true);
    }
  });
});

describe('목록의 어디를 보일지', () => {
  const normal = ladder(book([[101, 5], [102, 6]], [[100, 8], [99, 9]]), day(130, 71)); // 129~101 이 29줄, 100~72 가 29줄
  const at = (made: ReturnType<typeof ladder>, place: number) => prices(made.levels)[place];

  it('매도와 매수가 만나는 곳이 가운데에 온다', () => {
    const { before, after, place, last } = viewOf(normal, 5, null);
    expect({ before, after, place, last }).toEqual({ before: 0, after: 0, place: 24, last: 48 });
    expect([at(normal, place), at(normal, place + 9)]).toEqual([105, 96]);
  });

  it('상한가나 하한가에 가까우면 끝에서 멈춘다', () => {
    expect(viewOf(ladder(book([], [[130, 7]]), day(130, 71)), 5, null).place).toBe(0);
    expect(viewOf(ladder(book([[71, 7]], []), day(130, 71)), 5, null)).toMatchObject({ place: 48, last: 48 });
  });

  it('폭을 모르는 날에 한쪽 호가가 모자라면 빈 줄로 채워 가운데를 지킨다', () => {
    expect(viewOf(ladder(book([], [[100, 1], [99, 1], [98, 1]]), day(null, null)), 5, null)).toEqual({ before: 5, after: 2, place: 0, last: 0 });
  });

  it('폭이 좁아 줄이 모자라면 아래를 비운다', () => {
    const tiny = ladder(book([[11, 1]], [[10, 1]]), day(13, 7)); // 12, 11, 10, 9, 8
    expect(viewOf(tiny, 5, null)).toEqual({ before: 0, after: 5, place: 0, last: 0 });
  });

  it('스크롤해 둔 곳은 위에서 줄이 늘거나 줄어도 같은 가격이 맨 위에 있다', () => {
    const held = spotAt(normal.levels, 40.25); // 129 에서 40줄 아래인 89
    expect(held?.level.price).toBe(89);
    expect(viewOf(normal, 5, held).place).toBe(40.25);
    const gone = ladder(book([[101, 5], [110, 6]], [[100, 8], [99, 9]]), day(130, 71)); // 102~109 가 틈이 되어 여덟 줄이 사라진다
    expect(viewOf(gone, 5, held).place).toBe(32.25);
    expect(at(gone, 32)).toBe(89);
  });

  it('맨 위에 있던 가격이 틈이 되어 사라지면 바로 아래 가격이 맨 위에 온다', () => {
    const held = spotAt(normal.levels, 24); // 105
    const gone = ladder(book([[101, 5], [110, 6]], [[100, 8], [99, 9]]), day(130, 71));
    expect(at(gone, viewOf(gone, 5, held).place)).toBe(101);
  });

  it('줄이 하나도 없으면 붙들 곳도 없다', () => {
    expect(spotAt([], 3)).toBeNull();
    expect(viewOf(ladder(book([], []), day(null, null)), 5, null)).toEqual({ before: 5, after: 5, place: 0, last: 0 });
  });

  it('초점이 있는 줄은 가격을 따라가는 동안에도 보이는 곳에 있다', () => {
    expect(viewOf(normal, 5, null, 26).place).toBe(24); // 이미 보인다
    expect(viewOf(normal, 5, null, 20).place).toBe(20);
    expect(viewOf(normal, 5, null, 40).place).toBe(31);
  });
});

describe('지금 가격, 고가, 저가', () => {
  const made = (more: Partial<Book> = {}) => book([[101, 5], [102, 6]], [[100, 8], [99, 9]], more);
  const read = (from: Book, quote: Pick<Quote, 'price' | 'high' | 'low'>) => {
    const { levels } = ladder(from, day(null, null));
    const { now, sign, away } = signs(from, quote, levels);
    return { now, signs: levels.map((l) => sign(l.price)), away };
  };

  it('보이는 줄에 있으면 그 줄에 적는다', () => {
    expect(read(made(), { price: 101, high: 102, low: 99 })).toEqual({
      now: 101, signs: ['고가', null, null, '저가'], away: { now: null, high: null, low: null },
    });
  });

  it('보이는 줄에 없으면 값을 따로 적는다', () => {
    expect(read(made(), { price: 100.5, high: 130, low: 70 })).toEqual({
      now: 100.5, signs: [null, null, null, null], away: { now: 100.5, high: 130, low: 70 },
    });
  });

  it('하루 종일 한 가격이면 한 줄에 함께 적는다', () => {
    expect(read(made(), { price: 101, high: 101, low: 101 }).signs).toEqual([null, '고가·저가', null, null]);
  });

  it('장 마감 뒤에는 정규장의 종가가 아니라 그 호가에서 마지막으로 체결된 가격이 지금 가격이다', () => {
    const after = made({ session: 'after', price: 100 });
    expect(read(after, { price: 80, high: 102, low: 79 })).toMatchObject({ now: 100, away: { now: null, high: null, low: 79 } });
    expect(read({ ...after, price: null }, { price: 80, high: 102, low: 79 }).now).toBe(80);
  });

  it('장이 열리기 전에는 지난 거래일의 고가와 저가를 적지 않는다', () => {
    const before = made({ session: 'pre', price: 99 });
    expect(read(before, { price: 101, high: 102, low: 70 })).toEqual({
      now: 99, signs: [null, null, null, null], away: { now: null, high: null, low: null },
    });
  });

  it('모르는 값은 적지 않는다', () => {
    expect(read(made(), { price: null, high: null, low: null })).toEqual({
      now: null, signs: [null, null, null, null], away: { now: null, high: null, low: null },
    });
  });

  it('구석에 값을 적을 자리는 잔량도 표시도 없는 열이다', () => {
    const { levels } = ladder(book([[101, 5]], [[100, 8]]), day(104, 97)); // 103 102 101 100 99 98
    const none = () => null;
    const free = (from: number, to: number, sign: (price: number) => string | null = none) =>
      (['ask', 'bid'] as const).map((cell) => isFree(levels.slice(from, to), cell, sign));
    expect(free(0, 2)).toEqual([true, true]); // 열 단계 바깥
    expect(free(1, 3)).toEqual([false, true]); // 매도 잔량이 왼쪽에 있다
    expect(free(3, 5)).toEqual([true, false]);
    expect(free(2, 4)).toEqual([false, false]);
    expect(free(1, 3, (price) => (price === 102 ? '저가' : null))).toEqual([false, false]);
  });
});
