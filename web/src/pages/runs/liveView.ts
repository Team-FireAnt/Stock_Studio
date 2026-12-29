import { ordersOf, tradesOf } from '../../api/backtestResult';
import { minutesOf } from '../../api/compile';
import { kindWord } from '../../api/liveStrategy';
import { epochOf } from '../../api/market';
import type { Epoch, Order, Side, Trade } from '../../api/types';
import type { Light } from '../../parts/lamps';
import type { LiveBoard, LiveEntry } from '../../state/liveStrategies';

/** 팔지 않고 갖고 있는 종목. 서버가 준 체결에서 센 것이라 지금 가격과 평가 손익은 없다 */
export interface LiveHolding {
  symbol: string;
  name: string;
  quantity: number;
  /** 그때까지 산 주식의 평균 가격 */
  avg_price: number;
  /** 처음 산 때 */
  since: Epoch;
}

export interface LivePending {
  symbol: string;
  name: string;
  side: Side;
  quantity: number;
  /** 주문을 낸 봉의 종가. 서버가 주지 않았으면 null */
  signal_price: number | null;
}

/** 켜 둔 전략 하나를 화면의 모양으로 바꾼 것. 서버가 준 값만 쓰고, 주지 않은 것은 null 이나 빈 목록이다 */
export interface LiveView {
  /** 봉 하나의 길이(분) */
  interval: number;
  /** 체결된 주문과 체결되지 않은 주문 */
  orders: Order[];
  /** 다음 봉에서 체결될 주문 */
  pending: LivePending[];
  /** 사서 판 거래 */
  trades: Trade[];
  holdings: LiveHolding[];
  /** [봉이 시작한 시각, 평가 금액] */
  equity: [Epoch, number][];
  /** 마지막 평가 금액. 아직 끝난 봉이 없으면 null */
  value: number | null;
  /** 처음 가진 돈과 견준 손익과 수익률(%) */
  pnl: number | null;
  pnl_pct: number | null;
  /** 판 주식 기준 수익률(%). 서버가 센 값이고, 한 번도 팔지 않았으면 null */
  sold_pct: number | null;
  trade_count: number | null;
  fees: number;
  /** 전략이 알린 것. 최신이 앞이다 */
  signals: { t: Epoch; symbol: string; name: string; text: string }[];
}

export function liveViewOf({ result, pending, request }: Pick<LiveEntry, 'result' | 'pending' | 'request'>, nameOf: (code: string) => string): LiveView {
  const interval = minutesOf(result.interval);
  const dealt = tradesOf(result.fills, interval, nameOf, new Map());
  const equity = (result.equity ?? []).map(({ bar_close_time, value }): [Epoch, number] => [epochOf(bar_close_time) - interval * 60, value]);
  const value = equity.at(-1)?.[1] ?? null;
  return {
    interval, equity, value,
    orders: ordersOf(result, interval, nameOf),
    pending: pending.map((o) => ({ symbol: o.code, name: nameOf(o.code), side: o.side, quantity: o.shares, signal_price: o.signal_price ?? null })),
    trades: dealt.filter((t) => t.exit !== 'open'),
    holdings: dealt.filter((t) => t.exit === 'open').map((t) => ({ symbol: t.symbol, name: t.name, quantity: t.quantity, avg_price: t.buy_price, since: t.buy_t })),
    pnl: value === null ? null : value - request.cash,
    pnl_pct: value === null ? null : (value / request.cash - 1) * 100,
    sold_pct: result.return_pct, trade_count: result.trade_count,
    fees: result.fills.reduce((sum, f) => sum + (f.fee ?? 0) + (f.tax ?? 0), 0),
    signals: result.signals
      .map((s) => ({ t: epochOf(s.bar_close_time), symbol: s.code ?? '', name: nameOf(s.code ?? ''), text: s.name }))
      .reverse(),
  };
}

/** 켜 둔 것 하나의 등 */
export function lightOfLive({ state, gone }: Pick<LiveEntry, 'state' | 'gone'>, busy?: string): Light {
  if (busy) return { look: 'none', word: busy };
  if (gone) return { look: 'off', word: '사라짐' };
  return state === 'on' ? { look: 'on', word: '켜짐' } : state === 'error' ? { look: 'hold', word: '멈춤' } : { look: 'off', word: '꺼짐' };
}

/** 상단의 등. 켜져 있는 것이 있으면 초록이고, 돌다가 멈춘 것만 있으면 노랑이다. 서버에서 읽기 전에는 꺼져 있다고 하지 않는다 */
export function lightOfBoard({ entries, error }: LiveBoard, unlinked: boolean): Light {
  if (!entries) return unlinked ? { look: 'off', word: '꺼짐' } : { look: 'none', word: error ? '확인 못 함' : '확인 중' };
  const on = entries.filter((e) => e.state === 'on' && !e.gone).length;
  if (on) return { look: 'on', word: `${on}개 켜짐` };
  return entries.some((e) => e.state === 'error' && !e.gone) ? { look: 'hold', word: '멈춤' } : { look: 'off', word: '꺼짐' };
}

/** 켜 둔 전략은 끝난 1분봉마다 판단한다. 마지막으로 판단한 봉이 끝나고 이만큼(초) 지나도 새 봉이 없으면 시세가 오지 않는 것이다 */
export const STALL_S = 180;

/** 켜져 있는데 시세가 오지 않아 판단이 멈춰 있는지. judged 는 마지막으로 판단한 봉이 끝난 시각이다 */
export const isStalled = (on: boolean, judged: Epoch | null, now: Epoch): boolean => on && judged !== null && now - judged > STALL_S;

/** 상태 옆에 적는 한 문장 */
export function noteOf({ state, gone, kind, errors, read }: Pick<LiveEntry, 'state' | 'gone' | 'kind' | 'errors' | 'read'>): string {
  if (gone) return '시세 서버가 다시 켜져서 켜 둔 전략이 사라졌어요. 아래는 그 전에 받아 둔 결과예요. 다시 켜 주세요.';
  if (state === 'error') return `돌다가 멈췄어요. ${errors.map((e) => e.message).join(' ')}`.trim();
  if (state === 'off') return '꺼 둔 전략이에요. 결과는 같은 종류의 전략을 새로 켤 때까지 볼 수 있어요.';
  if (!read) return '결과를 읽고 있어요.';
  return kind === 'chart'
    ? `${kindWord(kind)}이에요. 사고파는 조건이 없어서 차트 표시와 알림만 해요.`
    : '끝난 1분봉마다 판단하고, 주문은 다음 봉의 시가에 모의로 체결돼요. 켠 뒤부터만 사고팔아요.';
}
