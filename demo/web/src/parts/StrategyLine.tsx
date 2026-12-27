import type { Strategy } from '../api/types';
import { isBlank } from '../editor/cards';
import { pct, signedWon } from '../format';
import { useRunOf } from '../state/strategies';
import { dirClass } from '../ui';
import { shortNote, whyOff } from './lamps';
import styles from './StrategyLine.module.css';

/** 전략의 상태 한 줄. 켜 두었으면 지금 상황이나 손익, 꺼 두었으면 켤 수 없는 까닭이나 마지막 백테스트 */
export function StrategyLine({ row }: { row: Strategy }) {
  const run = useRunOf(row.id);
  if (run) {
    const note = shortNote(run) ?? (row.chart_only ? '차트 표시와 알림만 해요' : null);
    if (note) return note;
    if (!run.trades && !run.pnl) return '아직 거래가 없어요';
    return (
      <>
        <span className={dirClass(run.pnl)}>{signedWon(run.pnl)}</span> · {run.trades ? `거래 ${run.trades}번` : '보유 중'}
      </>
    );
  }
  const why = whyOff(row);
  if (why) return isBlank(row.source) ? why : <b className={styles.bad}>{why}</b>;
  const test = row.last_backtest;
  if (row.chart_only) return '매매 없음';
  if (!test) return '검사 통과';
  return (
    <>
      백테스트 <span className={dirClass(test.return_pct)}>{pct(test.return_pct)}</span>
    </>
  );
}
