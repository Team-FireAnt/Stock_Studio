import { useEffect, useState } from 'react';
import { api, ApiError } from '../../api/client';
import type { Drawings, Preview } from '../../api/types';
import { useStatus } from '../../state/status';

/** 서버가 코드의 그림을 다시 그려 주는 가장 긴 기간(거래일) */
const MOST_DAYS = 10;
const DRAWS = /\b(plot|hline|highlight|mark)\s*\(/;

export interface Drawn {
  drawings?: Drawings;
  /** 그리지 못한 까닭. 코드가 그리는 것이 없으면 빈 글자 */
  note: string;
}

const NOTHING: Drawn = { note: '' };
const TOO_OLD: Drawn = { note: `코드가 그린 선은 최근 ${MOST_DAYS}거래일만 볼 수 있어요.` };
/** 거래를 오갈 때마다 다시 부탁하지 않게 기억한다 */
const drawn = new Map<string, Promise<Drawn>>();

function draw(source: string, symbol: string | undefined): Promise<Drawn> {
  const key = `${symbol ?? ''}\n${source}`;
  let answer = drawn.get(key);
  if (!answer) {
    answer = api
      .post<Preview>('/alchemy/preview', { source, symbol, days: MOST_DAYS })
      .then(({ drawings, error }) => ({ drawings, note: error }))
      .catch((e: unknown) => {
        drawn.delete(key);
        return { note: `코드가 그린 선을 불러오지 못했어요. ${e instanceof ApiError ? e.message : ''}`.trim() };
      });
    drawn.set(key, answer);
  }
  return answer;
}

/** 전략 코드가 day 의 차트에 그린 것. 결과에는 저장돼 있지 않아서 코드를 다시 돌려 얻는다. symbol 은 실행할 때 고른 종목 */
export function useDrawings(source: string, symbol: string | undefined, day: string): Drawn {
  const days = useStatus()?.days;
  const [got, setGot] = useState<{ source: string; drawn: Drawn } | null>(null);
  const draws = DRAWS.test(source);
  const recent = days !== undefined && days.slice(-MOST_DAYS).includes(day);
  useEffect(() => {
    if (!draws || !recent) return;
    let left = false;
    void draw(source, symbol).then((answer) => !left && setGot({ source, drawn: answer }));
    return () => void (left = true);
  }, [source, symbol, draws, recent]);
  if (!draws || !days) return NOTHING;
  if (!recent) return TOO_OLD;
  return got?.source === source ? got.drawn : NOTHING;
}
