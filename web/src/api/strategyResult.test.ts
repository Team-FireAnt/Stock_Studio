import { describe, expect, it } from 'vitest';
import { buildModel } from '../chart/model';
import { barOf, type TeamCandle } from './candles';
import { diagnosticOf, runOf, type TeamResult } from './strategyResult';

const at = (hm: string) => `2026-12-24T${hm}:00+09:00`;
const epoch = (hm: string) => Date.parse(at(hm)) / 1_000;
const two = (n: number) => String(n).padStart(2, '0');

/** 09:00 에 시작한 봉부터 1분봉 count 개. 종가는 100, 101, … */
const candles = (count: number): TeamCandle[] => Array.from({ length: count }, (_, i) => ({
  code: '042700', time: at(`09:${two(i)}`), bar_close_time: at(`09:${two(i + 1)}`), session: 'regular',
  open: 100 + i, high: 101 + i, low: 99 + i, close: 100 + i, volume: 10, traded_value: 1_000, prev_close: 98,
}));

const EMPTY: TeamResult = {
  ok: true, code: '042700', interval: '1m', return_pct: null, trade_count: 0,
  plots: [], markers: [], hlines: [], signals: [], fills: [], unfilled: [], errors: [],
};

describe('실행 결과(#72)', () => {
  const bars = candles(10).map(barOf);

  it('끝난 시각이 같은 봉에 값을 붙인다. 한 칸 밀리지 않는다', () => {
    const run = runOf({
      ...EMPTY,
      plots: [{ name: 'average', color: '#1E88E5', panel: '', unit: '원', points: [
        { bar_close_time: at('09:04'), value: null }, { bar_close_time: at('09:05'), value: 102 },
      ] }],
    }, bars);
    expect(run.drawings.plots[0]!.points).toEqual([[epoch('09:03'), null], [epoch('09:04'), 102]]);
    const model = buildModel({ symbol: '042700', tf: '1m', bars, drawings: run.drawings });
    const line = model.panes[0]!.layers[0]!.lines[0]!;
    expect(line.color).toBe('#1E88E5');
    expect([...line.values.slice(3, 6)]).toEqual([NaN, 102, NaN]); // 09:04~09:05 의 봉은 다섯째(4번)다
  });

  it('거래가 없어 비어 있던 시간 뒤의 봉도 끝난 시각으로 찾는다', () => {
    const gapped = bars.filter((_, i) => i !== 3); // 09:03 에 시작한 봉이 없다
    const run = runOf({ ...EMPTY, markers: [{ bar_close_time: at('09:05'), label: '돌파', color: '', shape: 'star', price: 101 }] }, gapped);
    expect(run.drawings.marks).toEqual([{ id: 'mark-0', name: '돌파', color: 'blue', symbol: '042700', line: 0, times: [epoch('09:04')] }]);
  });

  it('단위를 화면의 것으로 바꾼다. 퍼센트는 3 이 0.03 이 되고, 칸 이름이 있으면 아래 칸에 그린다', () => {
    const plot = (unit: '원' | '%' | '주' | '', panel = '') => ({ name: 'x', color: '', panel, unit, points: [{ bar_close_time: at('09:01'), value: 3 }] });
    const { plots } = runOf({ ...EMPTY, plots: [plot('원'), plot('%', '등락'), plot('주', '수량'), plot('', 'RSI')] }, bars).drawings;
    expect(plots.map((p) => [p.pane, p.unit, p.points[0]![1], p.color])).toEqual([
      ['price', 'price', 3, 'blue'], ['own', 'ratio', 0.03, 'orange'], ['own', 'quantity', 3, 'purple'], ['own', 'number', 3, 'teal'],
    ]);
  });

  it('체결은 체결된 봉에, 체결되지 않은 주문은 이유와 함께 남긴다', () => {
    const why = [{ text: 'close > average', left: 103, right: 101, unit: '원' as const, passed: true }];
    const run = runOf({
      ...EMPTY, return_pct: -2.9, trade_count: 1,
      fills: [
        { bar_close_time: at('09:05'), side: 'buy', shares: 5, price: 103, reason: 'strategy', profit: null, ordered_at: at('09:04'), conditions: why },
        { bar_close_time: at('09:09'), side: 'sell', shares: 5, price: 100, reason: 'stop_loss', profit: -15, ordered_at: at('09:08'), conditions: [] },
      ],
      unfilled: [{ bar_close_time: at('09:10'), side: 'buy', shares: 5, reason: 'end_of_data', ordered_at: at('09:10'), conditions: [] }],
    }, bars);
    expect(run.orders.map((o) => [o.id, o.side, o.origin, o.status, o.filled, o.avg_price, o.pnl])).toEqual([
      [1, 'buy', 'strategy', 'filled', 5, 103, null], [2, 'sell', 'stop_loss', 'filled', 5, 100, -15], [3, 'buy', 'strategy', 'cancelled', 0, null, null],
    ]);
    expect(run.orders[2]!.note).toBe('다음 봉이 없어서 체결되지 않았어요');
    expect(run.conditions.get(1)).toEqual(why);
    expect([run.returnPct, run.tradeCount]).toEqual([-2.9, 1]);
    const model = buildModel({ symbol: '042700', tf: '1m', bars, orders: run.orders });
    expect(model.deals.map((d) => [d.index, d.side, d.price])).toEqual([[4, 'buy', 103], [8, 'sell', 100]]);
  });

  it('에러가 난 결과는 그릴 것이 없고 에러만 있다', () => {
    const errors = [{ line: 3, column: 5, type: 'E_PARSE', message: '괄호가 닫히지 않았어요' }];
    const run = runOf({ ...EMPTY, ok: false, code: null, interval: null, trade_count: null, errors }, []);
    expect([run.ok, run.symbol, run.drawings.plots, run.orders, run.errors]).toEqual([false, null, [], [], errors]);
  });
});

describe('컴파일 에러', () => {
  const source = 'when close > 평균\n  buy 10주)\nend';
  const error = { line: 2, column: 10, type: 'E_PARSE', message: '괄호가 닫히지 않았어요' };

  it('줄과 칸을 편집기의 자리로 바꾼다. 끝을 모르면 그 줄의 끝까지다', () => {
    const { span, code, severity } = diagnosticOf(error, source);
    expect([code, severity]).toEqual(['E_PARSE', 'error']);
    expect(source.slice(span.start, span.end)).toBe(')');
    expect([span.line, span.col, span.end_line, span.end_col]).toEqual([2, 10, 2, 11]);
  });
  it('끝나는 자리를 주면 거기까지만 표시한다', () => {
    const { span } = diagnosticOf({ ...error, line: 1, column: 14, end_line: 1, end_column: 16 }, source);
    expect(source.slice(span.start, span.end)).toBe('평균');
  });
  it('줄을 모르는 실행 에러는 맨 앞에 붙인다', () => {
    const { span } = diagnosticOf({ line: null, column: null, type: 'E_RUN', message: '0 으로 나눴어요' }, source);
    expect([span.start, span.end, span.line]).toEqual([0, 0, 1]);
  });
});
