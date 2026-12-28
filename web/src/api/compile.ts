import { fetchStocks } from './stocks';
import { checkStrategy } from './strategyRequests';
import { diagnosticOf } from './strategyResult';
import type { CompileOut, StockRef, StrategySymbol } from './types';

/** "1m" → 1. 분봉이 아니면 1 */
export const minutesOf = (interval: string | null) => Number(/^(\d+)m$/.exec(interval ?? '')?.[1] ?? 1);

/** 주석과 글자를 뺀 코드. 낱말을 찾을 때 쓴다 */
const bare = (source: string) => source.replace(/"(?:[^"\\\n]|\\.)*"/g, '""').replace(/\/\/.*$/gm, '');

/** 사고파는 규칙이 있는지. 서버의 검사는 이것을 알려 주지 않아서 buy( 나 sell( 이 있는지로 본다 */
export const trades = (source: string) => /\b(?:buy|sell)\s*\(/.test(bare(source));
/** 기준 종목(leader)을 쓰는지. 쓰면 돌릴 때 기준 종목을 골라 보내야 한다 */
export const usesLeader = (source: string) => /\bleader\s*\./.test(bare(source));

const names = new Map<string, StockRef>();
/** 종목 코드의 이름. 한 번 읽은 것은 기억해 둔다. 서버가 모르는 코드는 코드를 이름으로 쓴다 */
export async function stocksOf(codes: readonly string[], signal?: AbortSignal): Promise<StockRef[]> {
  const unknown = codes.filter((code) => !names.has(code));
  for (const s of await fetchStocks(unknown, signal).catch(() => [])) names.set(s.code, { symbol: s.code, name: s.name, market: s.market });
  return codes.map((code) => names.get(code) ?? { symbol: code, name: code, market: 'KOSPI' });
}

/**
 * 코드를 시세 서버에 검사해 달라고 하고(#89), 편집기가 쓰는 모양으로 바꾼다.
 * Alchemy 코드에는 종목이 적혀 있지 않다. symbol 은 차트에 띄운 종목이고, 코드는 그 종목에 돌아간다.
 * 조건 카드와 실행 명령은 서버가 주지 않아 비어 있다.
 */
export async function compileSource(source: string, symbol?: string, signal?: AbortSignal): Promise<CompileOut> {
  const [checked, stocks] = await Promise.all([checkStrategy(source, signal), stocksOf(symbol ? [symbol] : [], signal)]);
  const role = trades(source) ? 'trade' : 'watch';
  const symbols: StrategySymbol[] = stocks.map((s) => ({ ...s, role }));
  return {
    ok: checked.ok, name: '', interval: minutesOf(checked.interval), symbols,
    // 서버는 통과했는지와 틀린 곳만 알려 준다. 그래서 검사는 한 가지로 묶는다
    diagnostics: checked.errors.map((e) => ({ ...diagnosticOf(e, source), check: 'syntax' as const })),
    checks: [{ id: 'syntax', label: '문법과 단위', ok: checked.ok, detail: '' }], cards: [], watches: [], listing: '',
  };
}
