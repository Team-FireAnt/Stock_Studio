import { backtestResultOf } from './backtestResult';
import { fetchCandles } from './candles';
import { minutesOf, stocksOf } from './compile';
import { LocalRefusal, localStrategies } from './localStrategies';
import { epochOf } from './market';
import { runOnServer } from './strategyRequests';
import type { Backtest, BacktestRequest, BacktestRow, Strategy } from './types';

/**
 * 백테스트는 시세 서버가 돌리고(#89, /strategy/run), 받은 결과는 이 브라우저에 저장한다. 서버에는 결과를 저장할 곳이 없다.
 * 결과 화면은 코드가 그린 선을 쓰지 않으므로 빼고 받는다(#136).
 * 화면이 쓰던 주소(/backtests)를 그대로 받는다. 결과가 커서 가장 새것부터 KEEP 개만 남긴다.
 */

const KEY = 'stock-studio.backtests.saved';
const KEEP = 8;

const load = (): Backtest[] => {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(saved) ? (saved as Backtest[]) : [];
  } catch {
    return [];
  }
};
function save(list: Backtest[]) {
  let kept = list.toSorted((a, b) => b.created - a.created).slice(0, KEEP);
  // 저장 공간이 모자라면 오래된 것부터 버린다
  while (kept.length) {
    try {
      return localStorage.setItem(KEY, JSON.stringify(kept));
    } catch {
      kept = kept.slice(0, -1);
    }
  }
}

/** 지금 이 탭에서 돌고 있는 것. 새로 고치면 사라지므로, 여기에 없는데 도는 중이라고 저장된 것은 멈춘 것이다 */
const running = new Set<number>();
/** 도는 것이 어디까지 왔는지. 자주 바뀌므로 저장하지 않고 읽을 때 얹는다 */
const live = new Map<number, Pick<Backtest, 'stage' | 'progress'>>();
const settle = (b: Backtest): Backtest =>
  b.status !== 'running' ? b
    : running.has(b.id) ? { ...b, stage: 'computing', ...live.get(b.id) }
    : { ...b, status: 'failed', error: '화면을 새로 열어서 멈췄어요. 다시 돌려 주세요.' };

const rowOf = ({ id, name, strategy_id, created, status, progress, stage, request, result }: Backtest): BacktestRow => ({
  id, name, strategy_id, created, status, progress, stage, from: request.from, to: request.to, summary: result?.summary ?? null,
});

function update(id: number, patch: Partial<Backtest>) {
  save(load().map((b) => (b.id === id ? { ...b, ...patch } : b)));
}

/** 끝까지 팔지 않은 종목의 마지막 종가 */
async function lastCloses(codes: readonly string[], to: string): Promise<Map<string, number>> {
  const before = epochOf(`${to}T00:00:00+09:00`) + 86_400;
  const found = await Promise.all(codes.map(async (code) => {
    const { candles } = await fetchCandles({ code, interval: '1m', before, count: 1 }).catch(() => ({ candles: [] }));
    return [code, candles.at(-1)?.close] as const;
  }));
  return new Map(found.filter((pair): pair is [string, number] => pair[1] !== undefined));
}

async function run(made: Backtest) {
  const { symbols = [], leader = null, from, to, cash, fee_pct, tax_pct } = made.request;
  const began = Date.now();
  try {
    // 서버는 계산을 마친 뒤에야 답을 보내기 시작한다. 그때부터는 받은 만큼을 안다
    const watch = (received: number | null) => live.set(made.id, { stage: 'receiving', progress: received ?? 0 });
    const result = await runOnServer({ source: made.source, codes: symbols, leader, from, to, cash, fee_pct, tax_pct, drawings: false }, undefined, watch);
    if (!result.ok) throw new Error(result.errors.map((e) => e.message).join(' ') || '돌리지 못했어요.');
    const stocks = await stocksOf([...symbols, ...(leader ? [leader] : [])]);
    const bought = new Map<string, number>();
    for (const f of result.fills) bought.set(f.code ?? '', (bought.get(f.code ?? '') ?? 0) + (f.side === 'buy' ? f.shares : -f.shares));
    const open = [...bought].filter(([, shares]) => shares > 0).map(([code]) => code);
    update(made.id, {
      status: 'done', progress: 1,
      result: backtestResultOf(result, {
        cash, interval: minutesOf(result.interval), stocks: stocks.slice(0, symbols.length), leader: leader ? stocks.at(-1)! : null,
        lastClose: await lastCloses(open, to), elapsedMs: Date.now() - began,
      }),
    });
  } catch (e) {
    update(made.id, { status: 'failed', error: e instanceof Error ? e.message : String(e) });
  } finally {
    running.delete(made.id);
    live.delete(made.id);
  }
}

function start(request: BacktestRequest): Backtest {
  const strategy = request.strategy_id === undefined ? null : (localStrategies('GET', `/strategies/${request.strategy_id}`) as Strategy);
  const source = request.source ?? strategy?.source ?? '';
  if (!request.symbols?.length) throw new LocalRefusal('사고팔 종목을 골라 주세요.', 400);
  const list = load();
  const made: Backtest = {
    id: Math.max(0, ...list.map((b) => b.id)) + 1, name: request.name ?? strategy?.name ?? '저장하지 않은 코드',
    strategy_id: strategy?.id ?? null, created: Math.floor(Date.now() / 1_000), status: 'running', progress: 0, error: '',
    request, source, result: null,
  };
  running.add(made.id);
  save([made, ...list]);
  void run(made);
  return made;
}

/** /backtests 로 가는 요청에 답한다. 다른 주소면 undefined */
export function localBacktests(method: string, path: string, body?: unknown): unknown {
  if (path === '/backtests') {
    if (method === 'GET') return load().map(settle).toSorted((a, b) => b.created - a.created).map(rowOf);
    if (method === 'POST') return start(body as BacktestRequest);
    return undefined;
  }
  const id = /^\/backtests\/(\d+)$/.exec(path)?.[1];
  if (id === undefined) return undefined;
  const found = load().find((b) => b.id === Number(id));
  if (!found) throw new LocalRefusal('지워진 백테스트예요.', 404);
  if (method === 'GET') return settle(found);
  if (method === 'DELETE') {
    save(load().filter((b) => b.id !== found.id));
    return null;
  }
  return undefined;
}
