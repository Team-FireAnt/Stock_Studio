import { describe, expect, it } from 'vitest';
import { backtestResultOf } from '../../api/backtestResult';
import type { ApiError } from '../../api/client';
import type { TeamCondition, TeamFill, TeamResult, TeamTraceRow, TeamUnfilled } from '../../api/strategyResult';
import type { Backtest } from '../../api/types';
import { kstEpoch } from '../../format';
import { doneAt, ordersBy } from './frames';
import { AFTER, askFor, BEFORE, sessionOf, valueOf, watchesOf, WHY } from './session';

const DAY = '2026-12-24';
const CODE = '042700';
const iso = (time: string, day = DAY) => `${day}T${time}:00+09:00`;
const at = (time: string, day = DAY) => kstEpoch(day, time);

const SOURCE = ['strategy "따라 사기"', 'if close > sma(close, 20) {', '  buy(10주)', '}', 'if rsi(14) > 70 { sell(all) }'].join('\n');
const above = (passed: boolean): TeamCondition => ({ text: 'close > sma(close, 20)', left: passed ? 185_300 : 184_000, right: 184_950.4, unit: '원', passed });
const hot = (passed: boolean): TeamCondition => ({ text: 'rsi(14) > 70', left: passed ? 71.234 : 55, right: 70, unit: '', passed });

const fill = (side: 'buy' | 'sell', ordered: string, closed: string, price: number, more: Partial<TeamFill> = {}): TeamFill => ({
  code: CODE, bar_close_time: iso(closed), side, shares: 10, price, reason: 'strategy', fee: 100, tax: side === 'sell' ? 300 : 0,
  profit: side === 'sell' ? 9_000 : null, ordered_at: iso(ordered), signal_price: price - 100, conditions: [], ...more,
});
const unfilled = (ordered: string, closed: string, code = CODE): TeamUnfilled =>
  ({ code, bar_close_time: iso(closed), side: 'buy', shares: 10, reason: 'no_cash', ordered_at: iso(ordered), signal_price: 185_000, conditions: [] });

/** 09:58 부터 10:08 까지의 봉. 10:00 봉에서 사기로 해서 10:01 봉의 시가에 사고, 10:05 봉에서 팔기로 해서 10:06 봉의 시가에 팔았다 */
const rows: TeamTraceRow[] = ['09:58', '09:59', '10:00', '10:01', '10:02', '10:03', '10:04', '10:05', '10:06', '10:07', '10:08'].map((time) => {
  const held = time > '10:00' && time < '10:06';
  return {
    bar_close_time: iso(time), conditions: [above(time === '10:00'), ...(held ? [hot(time === '10:05')] : [])],
    position: held ? { shares: 10, avg_entry_price: 185_400, return_pct: time === '10:05' ? 1.2 : -0.3 } : { shares: 0, avg_entry_price: null, return_pct: null },
  };
});

const answer = (more: Partial<TeamResult> = {}): TeamResult => ({
  ok: true, code: null, interval: '1m', return_pct: 0.5, trade_count: 1, plots: [], markers: [], hlines: [], signals: [],
  fills: [fill('buy', '10:00', '10:01', 185_400), fill('sell', '10:05', '10:06', 186_400)],
  // 이 거래보다 앞에 돈이 모자라 사지 못한 주문과, 다른 종목의 주문
  unfilled: [unfilled('09:59', '10:00'), unfilled('10:02', '10:03', '095610')],
  equity: [], trace: rows, errors: [], ...more,
});

const stored = (result: TeamResult = answer()): Backtest => ({
  id: 3, name: '따라 사기', strategy_id: null, created: 1, status: 'done', progress: 1, error: '', source: SOURCE,
  request: { symbols: [CODE, '095610'], leader: '000660', from: '2026-12-22', to: DAY, cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 },
  result: backtestResultOf(result, {
    cash: 10_000_000, interval: 1, lastClose: new Map(), elapsedMs: 0, leader: { symbol: '000660', name: 'SK하이닉스', market: 'KOSPI' },
    stocks: [{ symbol: CODE, name: '한미반도체', market: 'KOSPI' }, { symbol: '095610', name: '테스', market: 'KOSDAQ' }],
  }),
});
const made = (result: TeamResult = answer(), backtest = stored()) => sessionOf(backtest, askFor(backtest, 1, 1), result, 1);
const why = (f: () => unknown) => {
  try {
    f();
  } catch (e) {
    return (e as ApiError).message;
  }
  return null;
};

describe('다시 돌릴 요청', () => {
  it('저장된 값 그대로 보내고, 사기로 한 봉의 앞부터 판 봉의 뒤까지만 조건 값을 묻는다', () => {
    const { request, day, trade } = askFor(stored(), 1, 1);
    expect(request).toEqual({
      source: SOURCE, codes: [CODE, '095610'], leader: '000660', from: '2026-12-22', to: DAY, cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2,
      trace: { code: CODE, from: iso('09:30'), to: iso('10:16') },
    });
    expect([BEFORE, AFTER]).toEqual([30, 10]);
    expect([day, trade.no, trade.buy_t, trade.sell_t]).toEqual([DAY, 1, at('10:00'), at('10:05')]);
  });
  it('봉이 길면 그 길이만큼 넓게 묻는다', () => {
    const five = answer({ fills: [fill('buy', '10:00', '10:05', 185_400), fill('sell', '11:00', '11:05', 186_400)], unfilled: [] });
    const backtest = { ...stored(), result: backtestResultOf(five, { cash: 1, interval: 5, stocks: [], leader: null, lastClose: new Map(), elapsedMs: 0 }) };
    expect(askFor(backtest, 1, 5).request.trace).toEqual({ code: CODE, from: iso('07:30'), to: iso('11:55') });
  });
  it('산 날을 넘지 않는다. 그날 팔지 않았으면 그날의 끝까지 묻는다', () => {
    const early = answer({ fills: [fill('buy', '00:10', '00:11', 185_400)], unfilled: [] });
    expect(askFor(stored(early), 1, 1).request.trace).toEqual({ code: CODE, from: iso('00:00'), to: `${DAY}T23:59:59+09:00` });
    const later = answer({ fills: [fill('buy', '10:00', '10:01', 185_400), { ...fill('sell', '10:05', '10:06', 186_400), bar_close_time: iso('09:10', '2026-12-25'), ordered_at: iso('09:09', '2026-12-25') }] });
    expect(askFor(stored(later), 1, 1).request.trace!.to).toBe(`${DAY}T23:59:59+09:00`);
  });
  it('없는 거래와 끝나지 않은 백테스트는 그렇다고 말한다', () => {
    expect(why(() => askFor(stored(), 2, 1))).toBe(WHY.noTrade);
    expect(why(() => askFor({ ...stored(), result: null }, 1, 1))).toBe(WHY.notDone);
  });
});

describe('조건', () => {
  it('두 값을 단위에 맞춰 적고, 서버가 구하지 못한 값은 적지 않는다', () => {
    expect(valueOf(above(true))).toBe('왼쪽 185,300원, 오른쪽 184,950원');
    expect(valueOf(hot(true))).toBe('왼쪽 71.23, 오른쪽 70');
    expect(valueOf({ left: 3.456, right: 3, unit: '%' })).toBe('왼쪽 3.46%, 오른쪽 3%');
    expect(valueOf({ left: 120, right: null, unit: '주' })).toBe('왼쪽 120주');
    expect(valueOf({ left: null, right: null, unit: '원' })).toBe('값 없음');
  });
  it('처음 나온 순서로 한 번씩 늘어놓고, 코드에서 그 조건이 적힌 줄을 찾는다', () => {
    expect(watchesOf(rows, SOURCE)).toEqual([
      { id: 'close > sma(close, 20)', text: 'close > sma(close, 20)', symbol: null, per_member: false, line: 2 },
      { id: 'rsi(14) > 70', text: 'rsi(14) > 70', symbol: null, per_member: false, line: 5 },
    ]);
    expect(watchesOf(rows, 'if close>sma(close,20) {}')[0]!.line).toBe(1);
  });
});

describe('디버거의 장면', () => {
  const session = made();
  const { frames } = session;

  it('봉 하나가 한 장이고, 조건과 보유는 서버가 준 그대로다', () => {
    expect(frames.map((f) => f.t)).toEqual(rows.map((r) => Date.parse(r.bar_close_time) / 1_000));
    expect(frames[2]).toMatchObject({ t: at('10:00'), at: at('10:00'), position: null });
    expect(frames[2]!.lights).toEqual([{ id: 'close > sma(close, 20)', state: true, value: '왼쪽 185,300원, 오른쪽 184,950원', members: [] }]);
    expect(frames[7]!.lights.map((l) => l.state)).toEqual([false, true]);
    expect(frames[7]!.position).toEqual({ quantity: 10, avg_price: 185_400, return_pct: 1.2 });
    expect(session).toMatchObject({ backtest_id: 3, day: DAY, interval: 1, source: SOURCE });
    expect(session.symbols.map((x) => [x.symbol, x.role])).toEqual([[CODE, 'trade'], ['095610', 'trade'], ['000660', 'watch']]);
  });
  it('서버가 주지 않는 시장 등락률과 함께 있던 일은 비워 둔다', () => {
    expect(frames.every((f) => f.market_pct.KOSPI === null && f.market_pct.KOSDAQ === null)).toBe(true);
    expect(session.findings).toEqual([]);
  });
  it('사기로 한 봉에서 멈추고, 줄거리는 매수 직전, 매수, 매도다', () => {
    expect(session.start).toBe(2);
    expect(session.moments).toEqual([
      { kind: 'before', frame: 2, t: at('10:00'), title: '매수 직전', detail: '조건 1개 가운데 1개가 켜졌어요' },
      { kind: 'buy', frame: 3, t: at('10:01'), title: '매수', detail: '10주를 185,400원에 샀어요' },
      { kind: 'sell', frame: 8, t: at('10:06'), title: '매도', detail: '186,400원에 팔았어요 (+0.49%)' },
    ]);
  });
  it('주문은 이 거래의 것만이고, 신호가 난 가격은 서버가 준 주문을 낸 봉의 종가다', () => {
    expect(session.orders.map((o) => [o.side, o.t, o.signal_price, o.status])).toEqual([
      ['buy', at('10:00'), 185_300, 'filled'], ['sell', at('10:05'), 186_300, 'filled'],
    ]);
    expect(session.orders.map((o) => o.id)).toEqual(stored().result!.orders.filter((o) => o.symbol === CODE && o.filled).map((o) => o.id));
    expect(session.trade).toMatchObject({ no: 1, symbol: CODE, name: '한미반도체', signal_price: 185_300, buy_price: 185_400 });
  });
  it('주문을 낸 봉에는 결정이, 체결된 봉에는 체결이 적힌다. 다른 종목의 주문은 없다', () => {
    expect(frames.map((f) => f.events.map((e) => e.kind))).toEqual([[], ['decision'], ['reject', 'decision'], ['fill'], [], [], [], ['decision'], ['fill'], [], []]);
    expect(frames[3]!.events[0]).toMatchObject({ t: at('10:00'), symbol: CODE, text: '10주를 이 봉의 시가 185,400원에 샀어요.', order_id: session.orders[0]!.id });
    expect(frames[2]!.events[0]!.text).toBe('돈이 모자라서 사지 못했어요.');
    expect(frames.flatMap((f) => f.events).map((e) => e.seq)).toEqual([1, 2, 3, 4, 5, 6]);
  });
  it('멈춘 장까지의 주문만 보이고, 이 거래보다 앞의 일은 그렇게 적힌다', () => {
    expect(ordersBy(session.orders, frames, 1)).toEqual([]);
    expect(ordersBy(session.orders, frames, 2).map((o) => [o.side, o.status])).toEqual([['buy', 'open']]);
    expect(ordersBy(session.orders, frames, 8).map((o) => o.status)).toEqual(['filled', 'filled']);
    expect(doneAt(frames[1]!, session).map((e) => e.when)).toEqual(['이 거래 전']);
    expect(doneAt(frames[8]!, session).map((e) => e.when)).toEqual(['']);
  });
  it('손절로 판 주문은 손절이라고 적는다', () => {
    const stopped = answer({ fills: [fill('buy', '10:00', '10:01', 185_400), fill('sell', '10:05', '10:06', 180_000, { reason: 'stop_loss', profit: -55_000 })] });
    const got = made(stopped, stored(stopped));
    expect(got.moments.at(-1)).toMatchObject({ kind: 'sell', title: '손절' });
    expect(got.frames[7]!.events[0]!.text).toBe('손절 기준에 닿아 10주를 팔기로 했어요.');
  });
  it('그날 팔지 않았으면 받은 마지막 봉이 끝이고, 그때 가진 주식을 적는다', () => {
    const open = answer({
      fills: [fill('buy', '10:00', '10:01', 185_400)],
      trace: rows.map((r) => (r.bar_close_time > iso('10:00') ? { ...r, conditions: [above(false)], position: { shares: 10, avg_entry_price: 185_400, return_pct: 0.1 } } : r)),
    });
    const got = made(open, stored(open));
    expect(got.moments.at(-1)).toEqual({ kind: 'sell', frame: 10, t: at('10:08'), title: '그날의 마지막', detail: '10주를 팔지 않고 갖고 있었어요' });
    expect(got.orders.map((o) => o.side)).toEqual(['buy']);
  });
  it('서버가 주문을 낸 봉의 종가를 주지 않으면 신호가 난 가격을 모르는 채로 둔다', () => {
    const old = answer({ fills: answer().fills.map(({ signal_price: _, ...f }) => f), unfilled: [] });
    const got = made(old, stored(old));
    expect(got.orders.map((o) => o.signal_price)).toEqual([null, null]);
    expect(got.trade.signal_price).toBe(0);
  });
});

describe('장면을 만들지 못할 때', () => {
  it('옛 서버의 답에는 trace 칸이 없다. 빈 디버거 대신 그렇다고 말한다', () => {
    const { trace: _, ...old } = answer();
    expect(why(() => made(old))).toBe(WHY.oldServer);
  });
  it('그 구간에 봉이 없으면 봉을 받지 못했다고 말한다', () => {
    expect(why(() => made(answer({ trace: [] })))).toBe(WHY.noBars);
  });
  it('서버가 돌리지 못했으면 서버가 말한 까닭을 그대로 보여 준다', () => {
    const failed = answer({ ok: false, fills: [], unfilled: [], trace: [], errors: [{ line: null, column: null, type: 'E_RUN', message: '이 기간에는 봉이 없는 종목입니다: 042700' }] });
    expect(why(() => made(failed))).toBe('이 기간에는 봉이 없는 종목입니다: 042700');
  });
  it('다시 돌린 결과에 이 거래가 없으면 저장된 결과와 다르다고 말한다', () => {
    expect(why(() => made(answer({ fills: [] })))).toBe(WHY.changed);
    expect(why(() => made(answer({ trace: rows.slice(4) })))).toBe(WHY.changed);
  });
});
