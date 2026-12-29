import { ordersOf, tradesOf } from './backtestResult';
import { ApiError } from './client';
import { fetchCandles } from './candles';
import { minutesOf, stocksOf, trades as hasTrades, usesLeader } from './compile';
import { epochOf } from './market';
import { runStrategy } from './strategyRequests';
import { runOf } from './strategyResult';
import type { Preview } from './types';

/** 미리 볼 때는 돈이 모자라 막히는 주문이 없게 넉넉히 잡는다. 수수료와 세금은 따지지 않는다 */
const PLENTY = 10_000_000_000;

const dayOf = (iso: string) => iso.slice(0, 10);
const dayStart = (day: string) => epochOf(`${day}T00:00:00+09:00`);

/** 그 종목의 시세가 있는 마지막 날. 없으면 null */
export async function lastDayOf(code: string, signal?: AbortSignal): Promise<string | null> {
  const { candles } = await fetchCandles({ code, interval: '1d', count: 1 }, signal);
  return candles.length ? dayOf(candles.at(-1)!.time) : null;
}

/**
 * 코드를 그 종목의 마지막 하루에 돌려 본다(브라우저의 VM, #139). 전략 화면의 차트에 겹쳐 그린다.
 * 기준 종목(leader)을 쓰는 코드는 여기서 기준 종목을 고를 수 없어서 돌리지 않는다.
 */
export async function previewSource(source: string, symbol: string, signal?: AbortSignal): Promise<Preview> {
  if (usesLeader(source)) throw new ApiError('기준 종목(leader)을 쓰는 전략은 백테스트에서 기준 종목을 골라 돌려 주세요.', 400);
  const day = await lastDayOf(symbol, signal);
  if (!day) throw new ApiError('이 종목의 시세가 없어요.', 404);
  const [result, [stock]] = await Promise.all([
    runStrategy({ source, codes: [symbol], leader: null, from: day, to: day, cash: PLENTY, fee_pct: 0, tax_pct: 0 }, signal),
    stocksOf([symbol], signal),
  ]);
  const interval = minutesOf(result.interval);
  const nameOf = () => stock!.name;
  const run = runOf({ ...result, code: result.code ?? symbol }, []);
  return {
    from: dayStart(day), to: dayStart(day) + 86_400, drawings: run.drawings,
    symbols: [{ ...stock!, role: hasTrades(source) ? 'trade' : 'watch' }],
    orders: ordersOf(result, interval, nameOf), trades: tradesOf(result.fills, interval, nameOf, new Map()),
    error: result.ok ? '' : result.errors.map((e) => e.message).join(' '),
  };
}
