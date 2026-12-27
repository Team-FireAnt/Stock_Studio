import { Link } from 'react-router';
import type { Phase } from '../api/types';
import { hms } from '../format';
import { serverNow } from '../state/clock';
import { useIndices } from '../state/indices';
import { useLink, useNow, useStatus, type Link as LinkState } from '../state/status';
import { Change, Help, Icon, MARKET } from '../ui';
import styles from './StatusBar.module.css';

const TRADING: Phase[] = ['nxt_pre', 'regular', 'auction', 'after'];

const LINK: Record<LinkState, string> = {
  live: '실시간',
  stale: '시세 끊김',
  closed: '새 시세 없음',
  ended: '새 시세 없음',
  lost: '서버와 끊김',
  wait: '연결 중',
};

export function StatusBar() {
  const status = useStatus();
  const link = useLink();
  const lag = link === 'live' ? status?.feed.lag_s : null; // 시세가 거래소에서 여기까지 오는 데 걸린 시간
  return (
    <footer className={styles.bar}>
      <Link to="/data" className={styles.feed} data-tip="데이터가 들어오는 상태를 자세히 봐요">
        {status && (
          <span className={styles.phase} data-open={TRADING.includes(status.phase) || undefined}>
            {status.phase_label}
          </span>
        )}
        <span className={styles.link} data-state={link}>
          {(link === 'lost' || link === 'stale') && <Icon name="warning" size={14} />}
          {link === 'live' && status?.mode === 'sample' ? '지난 시세 재생 중' : LINK[link]}
        </span>
        {lag != null && <span className={styles.lag}>{lag.toFixed(1)}초 늦음</span>}
      </Link>
      <Markets />
      <Clock />
    </footer>
  );
}

function Markets() {
  const { data } = useIndices();
  if (!data?.items.length) return null;
  return (
    <div className={styles.markets}>
      {data.items.map((i) => (
        <span key={i.market}>
          {MARKET[i.market]} <Change pct={i.change_pct} />
        </span>
      ))}
      <Help text={data.note} plain className={styles.note}>수집 종목 기준</Help>
    </div>
  );
}

/** 1초마다 혼자 다시 그린다. 서버의 시각을 알기 전에는 이 컴퓨터의 시각을 보여 주지 않는다. 둘이 다르면 시계가 튄다 */
function Clock() {
  useNow();
  return <time className={styles.clock}>{useStatus() ? hms(serverNow()) : '--:--:--'} KST</time>;
}
