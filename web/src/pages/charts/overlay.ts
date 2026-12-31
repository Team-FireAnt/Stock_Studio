import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { previewSource } from '../../api/preview';
import type { Drawings, Epoch, Strategy, Timeframe } from '../../api/types';
import { isMinutes } from '../../chart';

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** 차트에 겹쳐 그릴 코드 */
export interface Overlay {
  /** 매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 뺀 코드. 아직 못 받았거나 겹칠 것이 없으면 null */
  source: string | null;
  error: string | null;
  retry: () => void;
}

/** 전략에서 그리는 부분만 남긴다. 이미 그리기만 하는 전략이면 코드를 그대로 쓴다 */
export function useOverlay(strategy: Strategy | undefined): Overlay {
  const [got, setGot] = useState<{ of: string; source: string | null; error: string | null } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const retry = () => {
    setGot(null);
    setAttempt((n) => n + 1);
  };
  const code = strategy?.source;
  const trades = strategy !== undefined && !strategy.chart_only;
  useEffect(() => {
    if (code === undefined || !trades) return;
    let left = false;
    const done = (source: string | null, error: string | null) => void (left || setGot({ of: code, source, error }));
    api.post<{ source: string }>('/alchemy/share-form', { source: code }).then(
      ({ source }) => done(source, null),
      (e: unknown) => done(null, messageOf(e)),
    );
    return () => void (left = true);
  }, [code, trades, attempt]);
  if (code !== undefined && !trades) return { source: code, error: null, retry };
  const mine = got && got.of === code ? got : null;
  return { source: mine?.source ?? null, error: mine?.error ?? null, retry };
}

/** 짧은 봉은 이틀이면 화면이 차고, 긴 봉은 서버가 돌려 주는 가장 긴 열흘을 본다 */
const daysFor = (tf: Timeframe) => (tf === '1m' || tf === '3m' ? 2 : 10);
/** 서버는 길어야 열흘을 돌려 보므로 주봉부터는 그릴 것이 없고, 전략은 1분보다 짧게 보지 않으므로 틱에도 맞지 않는다 */
const fits = (tf: Timeframe) => isMinutes(tf) || tf === '1d';
const UNFIT: CellDrawings = { drawings: undefined, error: '코드는 분봉과 일봉에만 겹쳐 그려요.' };
/** 새 봉이 생기고 앞의 봉이 굳기를 기다리는 시간(ms). 서버는 봉이 끝나고 2초 뒤에 조건을 본다 */
const SETTLE = 3_000;

export interface CellDrawings {
  drawings: Drawings | undefined;
  /** 그리지 못한 까닭. 서버의 오류이면 다음 봉이 생겼을 때 저절로 다시 해 본다 */
  error: string | null;
}

/**
 * 코드를 종목 하나에 돌려 본다. code 가 null 이면 쉰다.
 * 새 봉이 생길 때마다(newest) 다시 돌려서 실시간 차트의 끝까지 그림이 따라온다. 그동안은 앞의 그림을 둔다.
 */
export function useCellDrawings(
  code: string | null, symbol: string, tf: Timeframe, newest: Epoch | undefined,
): CellDrawings {
  const source = fits(tf) ? code : null;
  const days = daysFor(tf);
  const key = `${symbol} ${days} ${source}`;
  const [got, setGot] = useState<{ key: string; result: CellDrawings } | null>(null);
  const again = got?.key === key;
  useEffect(() => {
    if (source === null || newest === undefined) return;
    const control = new AbortController();
    const read = () =>
      previewSource(source, symbol, control.signal).then(
        ({ drawings, error }) => setGot({ key, result: { drawings, error: error || null } }),
        (e: unknown) => control.signal.aborted || setGot((was) => ({
          key, result: { drawings: was?.key === key ? was.result.drawings : undefined, error: messageOf(e) },
        })),
      );
    const timer = setTimeout(read, again ? SETTLE : 0);
    return () => {
      clearTimeout(timer);
      control.abort();
    };
    // again 은 새 봉마다 다시 읽을 때만 기다리게 할 뿐이라 바뀌어도 새로 읽지 않는다
  }, [key, newest]);
  if (!fits(tf)) return UNFIT;
  return again ? got.result : { drawings: undefined, error: null };
}
