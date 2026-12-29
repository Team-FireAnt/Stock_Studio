import { Link } from 'react-router';
import type { ApiState } from '../../api/client';
import type { BacktestRow } from '../../api/types';
import { mdhm, num, pct } from '../../format';
import { dirClass, Empty, Loaded, Panel, Skeleton } from '../../ui';
import s from './History.module.css';

/** 지난 백테스트. 누르면 그때의 결과가 그대로 열린다. current 는 지금 보고 있는 것 */
export function History({ rows, current }: { rows: ApiState<BacktestRow[]>; current: number | null }) {
  return (
    <Panel title="지난 백테스트" flush className={s.panel}>
      <Loaded from={rows} skeleton={<Waiting />}>
        {(list) =>
          list.length === 0 ? (
            <Empty title="아직 돌린 적이 없어요" text="돌린 결과는 여기에 쌓여서 언제든 다시 볼 수 있어요." />
          ) : (
            <ul className={s.list}>
              {list.map((row) => (
                <li key={row.id}>
                  <Link
                    to={`/backtests/${row.id}`} className={s.row} aria-current={row.id === current ? 'page' : undefined}
                  >
                    <span className="ellipsis">{row.name}</span>
                    <Outcome row={row} />
                    <small>{period(row)}</small>
                    <small>{mdhm(row.created)}</small>
                  </Link>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </Panel>
  );
}

function Outcome({ row: { status, progress, stage, summary } }: { row: BacktestRow }) {
  if (status === 'running') return <b className={s.quiet}>{stage === 'receiving' ? `${Math.round(progress * 100)}%` : '계산 중'}</b>;
  if (!summary) return <b className={s.failed}>실패</b>;
  return <b className={dirClass(summary.return_pct)}>{pct(summary.return_pct)}</b>;
}

const short = (day: string) => day.slice(5);
const period = ({ from, to, summary }: BacktestRow) =>
  `${from === to ? short(from) : `${short(from)}~${short(to)}`}${summary ? ` · ${num(summary.trades)}번` : ''}`;

const Waiting = () => (
  <ul className={s.list} aria-hidden>
    {[0, 1, 2].map((n) => (
      <li key={n} className={s.row}>
        <Skeleton width="65%" height={14} />
        <i />
        <Skeleton width="85%" height={12} />
      </li>
    ))}
  </ul>
);
