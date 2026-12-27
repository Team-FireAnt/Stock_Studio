import { Link } from 'react-router';
import { useApi } from '../../../api/client';
import type { RunRow } from '../../../api/types';
import { hm, longDay, signedWon } from '../../../format';
import { Chip, dirClass, Empty, Loaded, Panel, Skeleton } from '../../../ui';
import { replayPath } from '../../runs/path';
import { isOver } from '../../runs/words';
import styles from './PastReplays.module.css';
import { STATUS, TONE } from './status';

/** 지난 재생. 끝난 뒤에도 다시 열어 볼 수 있다 */
export function PastReplays({ className }: { className?: string }) {
  const runs = useApi<RunRow[]>('/runs?mode=replay', { every: 10_000 });
  const loading = <div className={styles.loading}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={44} />)}</div>;
  return (
    <Panel title="지난 재생" flush className={className}>
      <Loaded from={runs} skeleton={loading}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="아직 재생한 적이 없어요" text="재생한 하루는 여기에 남아서 나중에 다시 볼 수 있어요." />
          ) : (
            <ul className={styles.list}>
              {list.map((run) => <li key={run.id}><Row run={run} /></li>)}
            </ul>
          )
        }
      </Loaded>
    </Panel>
  );
}

const Row = ({ run }: { run: RunRow }) => (
  <Link to={replayPath(run.id)} className={styles.row}>
    <span className="ellipsis">{run.name}</span>
    <b className={dirClass(run.pnl)}>{signedWon(run.pnl)}</b>
    <span className={styles.small}>
      {longDay(run.day)} {hm(run.clock)}까지{run.trades > 0 && ` · 끝난 거래 ${run.trades}건`}
    </span>
    {isOver(run) ? (
      <span className={styles.small}>{STATUS[run.status]}</span>
    ) : (
      <Chip tone={TONE[run.status]}>{STATUS[run.status]}</Chip>
    )}
  </Link>
);
