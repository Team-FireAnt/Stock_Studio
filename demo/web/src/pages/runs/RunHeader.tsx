import type { ReactNode } from 'react';
import type { ApiError } from '../../api/client';
import type { Run } from '../../api/types';
import { hms, kst, signedWon, won } from '../../format';
import { useDayName } from '../../state/day';
import { Button, Change, dirClass, Panel } from '../../ui';
import { earnedBy } from './profits';
import styles from './RunHeader.module.css';

export interface RunHeaderProps {
  run: Run;
  /** 다시 읽지 못한 까닭. 그동안 화면은 멈춰 있다 */
  error: ApiError | null;
  onRetry: () => void;
  /** 왼쪽 끝. 무엇을 언제의 시세로 돌리는지 */
  lead: ReactNode;
  /** 돌고 있는지, 꺼졌는지 */
  state: ReactNode;
  /** 상태 옆의 한 문장 */
  note: ReactNode;
  /** 오른쪽 끝에 놓는 버튼 */
  actions: ReactNode;
  /** 아래 줄. 재생의 시간 막대나 오늘 남은 한도 */
  children?: ReactNode;
}

/** 실행의 맨 윗줄: 무엇을, 어떤 상태로 돌리는지와 지금까지의 결과 */
export function RunHeader({ run, error, onRetry, lead, state, note, actions, children }: RunHeaderProps) {
  const { account, clock } = run;
  const when = useDayName(kst(clock).day).short; // 재생하는 날도, 꺼진 전략의 마지막 날도 오늘이 아닐 수 있다
  const shared = run.mode === 'paper'; // 모의 계좌는 여러 전략이 함께 쓴다. 재생은 저마다 새 계좌를 쓴다
  const own = earnedBy(run);
  return (
    <Panel flush aria-label="실행 상태">
      <div className={styles.bar}>
        <div className={styles.lead}>{lead}</div>
        <time className={styles.clock} aria-label="전략이 보고 있는 시각">{hms(clock)}</time>
        <div className={styles.status}>
          <span className={styles.state}>{state}</span>
          {error ? (
            <p role="alert" className={styles.error}>
              {error.message} <Button size="s" onClick={onRetry}>다시 시도</Button>
            </p>
          ) : (
            <p role="status" className={styles.note}>{note}</p>
          )}
        </div>
        <dl className={styles.money}>
          {shared && (
            <div>
              <dt>이 전략의 손익</dt>
              <dd className={dirClass(own)}>{signedWon(own)}</dd>
            </div>
          )}
          <div>
            <dt>{shared ? '계좌 평가 금액' : '총 평가 금액'}</dt>
            <dd>{won(account.equity)}</dd>
          </div>
          <div>
            <dt>{shared && '계좌 '}{when} 손익</dt>
            <dd><Change pct={account.day_pnl_pct} amount={account.day_pnl} /></dd>
          </div>
        </dl>
        <div className={styles.actions}>{actions}</div>
      </div>
      {children}
    </Panel>
  );
}
