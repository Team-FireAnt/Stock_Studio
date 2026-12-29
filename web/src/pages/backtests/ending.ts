import type { Backtest } from '../../api/types';
import { num, pct } from '../../format';

export interface Following {
  /** 끝나기를 기다리는 백테스트 */
  waiting: number | null;
  /** 기다리다가 방금 끝난 백테스트. 다른 결과로 옮겨 가면 비운다 */
  ended: number | null;
}
export const NOTHING: Following = { waiting: null, ended: null };

/** 화면이 보는 것이 바뀔 때마다 부른다. 지난 결과를 열었을 때는 알리지 않고, 기다리던 것이 끝났을 때만 알리려고 센다 */
export function follow(now: Following, id: number | null, backtest: Backtest | undefined): Following {
  if (backtest?.status === 'running') {
    return now.waiting === backtest.id ? now : { waiting: backtest.id, ended: null };
  }
  if (backtest && now.waiting === backtest.id) return { waiting: null, ended: backtest.id };
  return now.ended !== null && now.ended !== id ? { ...now, ended: null } : now;
}

/** 끝난 것을 화면 낭독기로 알리는 말. 멈춘 까닭은 결과 자리의 오류 상자가 읽어 준다 */
export function endingOf({ result }: Backtest): string {
  if (!result) return '백테스트가 멈췄어요.';
  const { return_pct, trades } = result.summary;
  return `백테스트가 끝났어요. ${trades ? `수익률 ${pct(return_pct)}, 거래 ${num(trades)}번` : '한 번도 사지 않았어요.'}`;
}
