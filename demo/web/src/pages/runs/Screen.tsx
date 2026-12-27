import { useMemo, useState, type ReactNode } from 'react';
import type { Epoch } from '../../api/types';
import { Lights } from '../../parts/Lights';
import { useFocusMain } from '../../parts/useFocusMain';
import { cx, Panel, Skeleton } from '../../ui';
import { CodeDialog } from './CodeDialog';
import { Journal } from './Journal';
import { Ledger, type LedgerTab } from './Ledger';
import { marketLine, type RunView } from './merge';
import { RunCharts } from './RunCharts';
import styles from './Screen.module.css';
import { isOver, metLine } from './words';

export interface ScreenProps {
  view: RunView;
  /** 맨 윗줄. 코드를 여는 버튼이 여기에 있다 */
  head: (showCode: () => void) => ReactNode;
}

/** 실행 하나: 차트, 조건별 신호등, 전략의 판단, 사고판 기록. 켜 둔 전략과 하루 재생이 함께 쓴다 */
export function Screen({ view, head }: ScreenProps) {
  const { run } = view;
  const [tab, setTab] = useState<LedgerTab>('orders');
  /** 전략의 판단에서 누른 주문과 차트에서 볼 그 시각. 도는 동안 차트는 지금을 따라가므로, 그때 누른 주문에는 시각이 없다 */
  const [picked, setPicked] = useState<{ order: number; t: Epoch | null } | null>(null);
  const [line, setLine] = useState<number | null>(null);
  const focusMain = useFocusMain();
  const over = isOver(run);
  if (!over && picked && picked.t !== null) setPicked(null); // 되감아서 그 주문이 아직 없던 때로 돌아갔다
  const market = useMemo(() => {
    const points = marketLine(run.market);
    return points.length ? { name: '코스피', points } : undefined;
  }, [run.market]);

  function showOrder(id: number) {
    setTab('orders');
    const t = over ? run.orders.find((o) => o.id === id)?.t : null;
    setPicked({ order: id, t: t ?? null });
  }

  function showWhole() {
    setPicked(null);
    focusMain(); // 누른 버튼이 사라진다
  }

  const on = run.lights.filter((l) => l.state).length;
  const met = metLine(run);
  return (
    <>
      {head(() => setLine(0))}
      <div className={styles.grid}>
        <RunCharts view={view} market={market} focus={picked?.t ?? null} onWhole={showWhole} onLine={setLine} />
        <div className={styles.side}>
          <Panel
            title="조건별 신호등"
            sub={run.watches.length > 0 && `${run.drawings.interval}분봉마다 확인 · ${run.watches.length}개 가운데 ${on}개 켜짐`}
            flush className={styles.lights}
          >
            {met && <p className={cx(styles.met, 'ellipsis')}>{met}</p>}
            <Lights watches={run.watches} lights={run.lights} onLine={setLine} />
          </Panel>
          <Journal events={run.events} orders={run.orders} onOrder={showOrder} />
        </div>
        <Ledger run={run} tab={tab} onTab={setTab} order={picked?.order ?? null} onLine={setLine} />
      </div>
      <CodeDialog run={run} line={line} onClose={() => setLine(null)} />
    </>
  );
}

/** 처음 읽는 동안. 다 읽은 화면과 같은 자리에 같은 상자를 둔다 */
export const ScreenBones = () => (
  <>
    <Panel className={styles.headBones}><Skeleton height="100%" /></Panel>
    <div className={cx(styles.grid, styles.bones)} aria-busy>
      <Panel><Skeleton height="100%" /></Panel>
      <div className={styles.side}>
        <Panel className={styles.lights}><Skeleton height={320} /></Panel>
        <Panel><Skeleton height="100%" /></Panel>
      </div>
      <Panel><Skeleton height="100%" /></Panel>
    </div>
  </>
);
