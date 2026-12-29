import { useEffect, useState } from 'react';
import { api, ApiError, type ApiState } from '../../api/client';
import { minutesOf } from '../../api/compile';
import { checkStrategy, runStrategy } from '../../api/strategyRequests';
import type { Backtest, DebugSession } from '../../api/types';
import { askFor, sessionOf } from './session';

/** 거래를 오갈 때마다 다시 돌리지 않게 기억한다. 백테스트는 끝난 뒤에 바뀌지 않는다 */
const made = new Map<string, Promise<DebugSession>>();

/** 저장된 백테스트를 같은 값으로 다시 돌리면서, no 번 거래의 앞뒤만 봉마다의 조건 값을 받는다(#117) */
async function make(backtest: Backtest, no: number): Promise<DebugSession> {
  const checked = await checkStrategy(backtest.source);
  if (!checked.ok) throw new ApiError(checked.errors.map((e) => e.message).join(' ') || '코드를 읽지 못했어요.', 0);
  const interval = minutesOf(checked.interval);
  const asked = askFor(backtest, no, interval);
  return sessionOf(backtest, asked, await runStrategy(asked.request), interval);
}

/** 백테스트는 이 브라우저에 저장돼 있다. 지우고 새로 돌리면 번호가 다시 쓰이므로 만든 때까지 본다 */
async function sessionFor(id: number, no: number): Promise<DebugSession> {
  const backtest = await api.get<Backtest>(`/backtests/${id}`);
  const key = `${id}/${backtest.created}/${no}`;
  let answer = made.get(key);
  if (!answer) {
    answer = make(backtest, no);
    answer.catch(() => made.delete(key));
    made.set(key, answer);
  }
  return answer;
}

interface Got {
  key: string;
  data?: DebugSession;
  error?: ApiError;
}

/** 디버거가 넘겨 볼 거래 하나의 장면. 실패하면 한국어 까닭이 error 에 있고, reload 로 다시 돌린다 */
export function useSession(id: number, no: number): Pick<ApiState<DebugSession>, 'data' | 'error' | 'reload'> {
  const key = `${id}/${no}`;
  const [got, setGot] = useState<Got | null>(null);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let left = false;
    sessionFor(id, no).then(
      (data) => !left && setGot({ key: `${id}/${no}`, data }),
      (e: unknown) => !left && setGot({ key: `${id}/${no}`, error: e instanceof ApiError ? e : new ApiError(e instanceof Error ? e.message : String(e), 0) }),
    );
    return () => {
      left = true;
    };
  }, [id, no, turn]);
  const now = got?.key === key ? got : null;
  return { data: now?.data, error: now?.error ?? null, reload: async () => setTurn((n) => n + 1) };
}
