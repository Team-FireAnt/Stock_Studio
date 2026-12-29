import { useEffect, useState } from 'react';
import { ApiError } from '../../api/client';
import { runStrategy } from '../../api/strategyRequests';
import { runOf } from '../../api/strategyResult';
import type { Drawings } from '../../api/types';

const DRAWS = /\b(plot|hline|marker)\s*\(/;
/** 그림만 다시 얻을 때는 돈이 모자라 막히는 일이 없게 넉넉히 잡는다 */
const PLENTY = 10_000_000_000;

export interface Drawn {
  drawings?: Drawings;
  /** 그리지 못한 까닭. 코드가 그리는 것이 없으면 빈 글자 */
  note: string;
}

const NOTHING: Drawn = { note: '' };
/** 거래를 오갈 때마다 다시 부탁하지 않게 기억한다 */
const drawn = new Map<string, Promise<Drawn>>();

function draw(source: string, symbol: string, leader: string | null, day: string): Promise<Drawn> {
  const key = [symbol, leader ?? '', day, source].join('\n');
  let answer = drawn.get(key);
  if (!answer) {
    answer = runStrategy({ source, codes: [symbol], leader, from: day, to: day, cash: PLENTY, fee_pct: 0, tax_pct: 0 })
      .then((result) => ({ drawings: runOf({ ...result, code: result.code ?? symbol }, []).drawings, note: result.errors.map((e) => e.message).join(' ') }))
      .catch((e: unknown) => {
        drawn.delete(key);
        return { note: `코드가 그린 선을 불러오지 못했어요. ${e instanceof ApiError ? e.message : ''}`.trim() };
      });
    drawn.set(key, answer);
  }
  return answer;
}

/** 전략 코드가 day 에 그 종목의 차트에 그린 것. 결과에는 저장돼 있지 않아서 그 하루를 다시 돌려 얻는다 */
export function useDrawings(source: string, symbol: string, leader: string | null, day: string): Drawn {
  const [got, setGot] = useState<{ key: string; drawn: Drawn } | null>(null);
  const draws = DRAWS.test(source);
  const key = [symbol, leader ?? '', day, source].join('\n');
  useEffect(() => {
    if (!draws) return;
    let left = false;
    void draw(source, symbol, leader, day).then((answer) => !left && setGot({ key, drawn: answer }));
    return () => void (left = true);
  }, [source, symbol, leader, day, draws, key]);
  return draws && got?.key === key ? got.drawn : NOTHING;
}
