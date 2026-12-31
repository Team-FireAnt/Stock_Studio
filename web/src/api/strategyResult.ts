import { epochOf as epoch } from './market';
import type { BarTuple, Diagnostic, Drawings, Epoch, Order, Side, Unit } from './types';

/**
 * 전략을 실행한 결과(#72)를 화면의 모양으로 바꾼다.
 * 결과는 봉이 끝난 시각(bar_close_time)을 적고, 화면은 봉이 시작한 시각으로 자리를 잡는다. 그래서 끝난 시각이 같은 봉을 찾아 그 봉의 시작 시각으로 옮긴다.
 */

/** 값의 단위. "%" 면 3 이 3% 다 */
export type TeamUnit = '원' | '%' | '주' | '';

export interface TeamCondition {
  text: string;
  left: number | null;
  right: number | null;
  unit: TeamUnit;
  passed: boolean;
}
export interface TeamFill {
  /** 어느 종목인지(#89). 시세에 종목 코드가 없으면 null */
  code?: string | null;
  /** 체결된 봉이 끝난 시각. 체결은 그 봉의 시가에 된다(#52) */
  bar_close_time: string;
  side: Side;
  shares: number;
  price: number;
  reason: 'strategy' | 'stop_loss';
  /** 그 체결에서 낸 수수료와 세금(원) */
  fee?: number;
  tax?: number;
  /** 그 매도로 벌거나 잃은 돈(원). 수수료와 세금, 살 때 낸 수수료의 몫을 이미 뺐다. 매수는 null */
  profit: number | null;
  /** 주문을 낸 봉이 끝난 시각 */
  ordered_at: string;
  /** 주문을 낸 봉의 종가(원). 체결 가격과의 차이가 슬리피지다. 옛 서버의 답에는 없다 */
  signal_price?: number | null;
  conditions: TeamCondition[];
}
export interface TeamUnfilled {
  code?: string | null;
  bar_close_time: string;
  side: Side;
  shares: number;
  /** no_cash 는 돈이 모자라서 사지 못한 것이다 */
  reason: 'no_price' | 'end_of_data' | 'halted' | 'no_cash';
  ordered_at: string;
  signal_price?: number | null;
  conditions: TeamCondition[];
}
/** 봉 하나가 끝났을 때의 조건 값과 보유(#117). 손절은 전략의 조건이 아니라서 없고, position.return_pct 로 본다 */
export interface TeamTraceRow {
  bar_close_time: string;
  /** if 와 signal 에 적은 조건. 같은 조건을 여러 번 적었으면 한 번만 온다 */
  conditions: TeamCondition[];
  /** 가진 주식이 없으면 shares 가 0 이고 뒤의 둘은 null 이다 */
  position: { shares: number; avg_entry_price: number | null; return_pct: number | null };
}
/** 전략을 실행한 결과(#72). 에러가 나면 ok 가 false 이고 목록은 모두 비어 있다 */
export interface TeamResult {
  ok: boolean;
  code: string | null;
  /** 봉 하나의 길이. 1분봉이면 "1m" */
  interval: string | null;
  return_pct: number | null;
  trade_count: number | null;
  /** 선, 표식, 기준선, 알림에도 종목마다 code 가 붙는다(#89) */
  plots: { code?: string | null; name: string; color: string; panel: string; unit: TeamUnit; points: { bar_close_time: string; value: number | null }[] }[];
  markers: { code?: string | null; bar_close_time: string; label: string; color: string; shape: string; price: number | null }[];
  /** 가로 기준선. 화면은 아직 그리지 않는다 */
  hlines?: { code?: string | null; value: number; color: string; panel: string; unit: TeamUnit }[];
  signals: { code?: string | null; bar_close_time: string; name: string }[];
  fills: TeamFill[];
  unfilled: TeamUnfilled[];
  /** 1분마다의 평가 금액(현금 + 보유 주식). 처음 가진 돈을 보냈을 때만 온다(#89) */
  equity?: { bar_close_time: string; value: number }[];
  /** 요청에 trace 를 적은 종목의 봉마다 한 줄(#117). 적지 않았으면 빈 목록이고, 옛 서버의 답에는 칸이 없다 */
  trace?: TeamTraceRow[];
  errors: TeamError[];
}

export interface TeamError {
  line: number | null;
  column: number | null;
  /** 틀린 부분이 끝나는 자리. 지금은 오지 않는다(#89). 없으면 그 줄의 끝까지 표시한다 */
  end_line?: number | null;
  end_column?: number | null;
  type: string;
  message: string;
}

export interface TeamRun {
  ok: boolean;
  symbol: string | null;
  /** 전략이 보는 봉의 길이(분) */
  interval: number;
  /** 판 주식 기준 수익률(%). 한 번도 안 팔았으면 null */
  returnPct: number | null;
  tradeCount: number | null;
  drawings: Drawings;
  /** 체결된 주문과 체결되지 않은 주문. 주문을 낸 순서다 */
  orders: Order[];
  /** 주문 번호(Order.id)마다, 그 주문을 낸 봉의 조건 값 */
  conditions: Map<number, TeamCondition[]>;
  /** 알림. t 는 봉이 시작한 시각 */
  signals: { t: Epoch; name: string }[];
  errors: TeamError[];
}

/**
 * 에러 하나를 편집기에 표시할 모양으로. 줄과 칸은 1 부터 세고, 칸은 글자 수로 센다(alchemy/spec/language.md).
 * 줄을 모르는 실행 에러는 코드의 맨 앞에 붙인다. 끝나는 자리를 모르면 그 줄의 끝까지 표시한다.
 */
export function diagnosticOf(e: TeamError, source: string): Diagnostic {
  const lines = source.split('\n');
  const starts = lines.reduce<number[]>((at, text) => [...at, at.at(-1)! + text.length + 1], [0]);
  /** 글자 수로 센 칸을 편집기가 쓰는 UTF-16 자리로 */
  const offset = (line: number, column: number) => {
    const text = lines[line - 1] ?? '';
    return (starts[line - 1] ?? source.length) + [...text].slice(0, Math.max(0, column - 1)).join('').length;
  };
  const line = Math.min(Math.max(e.line ?? 1, 1), lines.length);
  const col = e.line === null ? 1 : Math.max(e.column ?? 1, 1);
  const end_line = e.end_line ?? line;
  const end_col = e.end_column ?? (e.line === null ? 1 : [...lines[line - 1]!].length + 1);
  const start = offset(line, col);
  return {
    code: e.type, severity: 'error', message: e.message, hint: '', fixes: [], related: [], check: null,
    span: { start, end: Math.max(start, offset(end_line, end_col)), line, col, end_line, end_col },
  };
}

/** "1m" → 1. 분봉이 아니면 1 */
const minutesOf = (interval: string | null) => Number(/^(\d+)m$/.exec(interval ?? '')?.[1] ?? 1);

const UNITS: Record<TeamUnit, Unit> = { 원: 'price', '%': 'ratio', 주: 'quantity', '': 'number' };
/** 화면은 비율을 0.03 으로 쓴다 */
const valueOf = (v: number | null, unit: TeamUnit) => (v === null || unit !== '%' ? v : v / 100);

/** 색을 정하지 않은 선과 표식에 차례로 주는 색 */
const DEFAULT_COLORS = ['blue', 'orange', 'purple', 'teal', 'pink', 'yellow', 'green'];

const WHY_UNFILLED: Record<TeamUnfilled['reason'], string> = {
  no_price: '다음 봉에 시가가 없어서 체결되지 않았어요',
  end_of_data: '다음 봉이 없어서 체결되지 않았어요',
  halted: '거래정지라서 체결되지 않았어요',
  no_cash: '돈이 모자라서 사지 못했어요',
};

/**
 * 결과를 화면의 모양으로 바꾼다. bars 는 그 결과를 낸 봉이고(전략과 같은 길이의 봉), 끝난 시각으로 봉을 찾는 데 쓴다.
 * 가로 기준선(hlines)은 아직 옮기지 않는다. 표식의 모양(shape)과 높이(price)는 화면에 그릴 곳이 없어 버린다.
 */
export function runOf(result: TeamResult, bars: readonly BarTuple[]): TeamRun {
  const interval = minutesOf(result.interval);
  const symbol = result.code ?? '';
  const starts = new Map(bars.map((b) => [b[7] ?? b[0] + interval * 60, b[0]]));
  /** 끝난 시각이 같은 봉의 시작 시각. 받은 봉에 없으면 봉의 길이만큼 앞이다 */
  const startOf = (closed: string): Epoch => starts.get(epoch(closed)) ?? epoch(closed) - interval * 60;
  const color = (given: string, i: number) => given || DEFAULT_COLORS[i % DEFAULT_COLORS.length]!;

  const plots: Drawings['plots'] = result.plots.map((p, i) => ({
    id: `plot-${i}`, name: p.name, color: color(p.color, i), pane: p.panel ? 'own' : 'price', unit: UNITS[p.unit], symbol: p.code ?? symbol, line: 0,
    points: p.points.map(({ bar_close_time, value }) => [startOf(bar_close_time), valueOf(value, p.unit)]),
  }));

  // 글자와 색이 같은 표식은 한 가지로 묶는다
  const marks = new Map<string, Drawings['marks'][number]>();
  for (const m of result.markers) {
    const key = `${m.code ?? ''}\n${m.label}\n${m.color}`;
    const mark = marks.get(key) ?? { id: `mark-${marks.size}`, name: m.label, color: color(m.color, plots.length + marks.size), symbol: m.code ?? symbol, line: 0, times: [] };
    mark.times.push(startOf(m.bar_close_time));
    marks.set(key, mark);
  }

  const conditions = new Map<number, TeamCondition[]>();
  const order = (o: TeamFill | TeamUnfilled): Omit<Order, 'id'> => {
    const fill = 'price' in o ? o : null;
    return {
      run_id: null, t: epoch(o.ordered_at), symbol: o.code ?? symbol, name: '', side: o.side, origin: fill?.reason ?? 'strategy',
      limit_price: null, quantity: o.shares, filled: fill ? o.shares : 0, avg_price: fill?.price ?? null, signal_price: null,
      status: fill ? 'filled' : 'cancelled', note: fill ? '' : WHY_UNFILLED[(o as TeamUnfilled).reason], line: null,
      // 체결은 그 봉의 시가에 되므로, 체결 시각은 그 봉이 시작한 시각이다
      fills: fill ? [{ t: startOf(fill.bar_close_time), price: fill.price, quantity: fill.shares, basis: 'trade' }] : [],
      fee: fill?.fee ?? 0, tax: fill?.tax ?? 0, pnl: fill?.profit ?? null, pnl_pct: null, trigger: null,
    };
  };
  const orders = [...result.fills, ...result.unfilled]
    .map((o) => ({ made: order(o), why: o.conditions }))
    .sort((a, b) => a.made.t - b.made.t)
    .map(({ made, why }, i) => {
      conditions.set(i + 1, why);
      return { id: i + 1, ...made };
    });

  return {
    ok: result.ok, symbol: result.code, interval, returnPct: result.return_pct, tradeCount: result.trade_count,
    drawings: { interval, plots, hlines: [], highlights: [], marks: [...marks.values()] },
    orders, conditions,
    signals: result.signals.map((s) => ({ t: startOf(s.bar_close_time), name: s.name })),
    errors: result.errors,
  };
}
