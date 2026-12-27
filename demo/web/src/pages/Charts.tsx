import { useMemo } from 'react';
import { useApi } from '../api/client';
import type { Strategy } from '../api/types';
import { useStudies } from '../chart';
import { useStore } from '../state/store';
import { Button, Page } from '../ui';
import { gridOf, shownIn } from './charts/board';
import { Cell, withoutPanes } from './charts/Cell';
import styles from './charts/Charts.module.css';
import { useOverlay } from './charts/overlay';
import { board as store } from './charts/store';
import { Tools } from './charts/Tools';

/** 멀티차트: 여러 종목을 같은 시각에 맞춰 나란히 본다 */
export default function Charts() {
  const board = useStore(store);
  const [studies, setStudies] = useStudies('charts');
  const flat = useMemo(() => withoutPanes(studies), [studies]);
  const strategies = useApi<Strategy[]>('/strategies').data;
  const overlay = useOverlay(strategies?.find((s) => s.id === board.overlay && s.ok));
  const { cols, rows, tall } = gridOf(board.shape);
  return (
    <Page title="멀티차트" hideTitle fill>
      <Tools {...{ board, studies, strategies }} onStudies={setStudies} />
      {overlay.error && (
        <p role="alert" className={styles.failed}>
          겹쳐 그릴 코드를 받지 못했어요. {overlay.error}
          <Button size="s" onClick={overlay.retry}>다시 시도</Button>
        </p>
      )}
      <div className={styles.board} style={{ '--cols': cols, '--rows': rows } as React.CSSProperties}>
        {shownIn(board).map((cell, i) => (
          <Cell
            key={i} at={i} {...{ cell, studies, flat }} source={overlay.source} sync={board.sync ? 'charts' : undefined}
            className={tall && i === 0 ? styles.tall : undefined}
          />
        ))}
      </div>
    </Page>
  );
}
