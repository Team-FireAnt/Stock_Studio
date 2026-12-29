import { useState } from 'react';
import { Link } from 'react-router';
import { isUnlinked } from '../api/client';
import type { Strategy } from '../api/types';
import { PAPER_NOTE } from '../parts/lamps';
import { Bulb } from '../parts/StrategyLamp';
import { StrategyLine } from '../parts/StrategyLine';
import { useFocusMain } from '../parts/useFocusMain';
import { lightOfBoard } from '../pages/runs/liveView';
import { LiveLamp } from '../pages/strategies/LiveLamp';
import { isOn, liveOf, useLive, type LiveBoard } from '../state/liveStrategies';
import { keepOrder } from '../state/names';
import { useStrategyList } from '../state/strategies';
import { livePath } from '../state/switching';
import { ButtonLink, cx, Empty, Loaded, Popover, Skeleton } from '../ui';
import styles from './MyStrategies.module.css';

/** 상단의 등. 시세 서버에 켜 둔 전략이 있는지 어느 화면에서나 보이고, 누르면 내 전략 목록이 열린다 */
export function MyStrategies() {
  const board = useLive();
  const { look, word } = lightOfBoard(board, isUnlinked(board.error));
  const focusMain = useFocusMain();
  return (
    <Popover
      label="내 전략" align="end" className={styles.panel}
      trigger={(props) => (
        <button {...props} type="button" aria-label={`내 전략 ${word}`} className={styles.lamp}>
          <Bulb look={look} />
          <span><span className={styles.what}>전략 </span>{word}</span>
        </button>
      )}
    >
      {(close) => (
        <List
          entries={board.entries}
          onGo={() => {
            close();
            focusMain(); // 누른 줄이 목록과 함께 사라진다
          }}
        />
      )}
    </Popover>
  );
}

/** onGo 는 목록에서 고른 곳으로 갈 때 부른다 */
function List({ entries, onGo }: { entries: LiveBoard['entries']; onGo: () => void }) {
  const list = useStrategyList();
  const on = (id: number) => isOn(liveOf(entries, id));
  // 켠 것이 먼저 온다. 열려 있는 동안에는 켜고 꺼도 자리를 지켜서, 이어 누를 때 다른 줄을 누르지 않는다
  const [order, setOrder] = useState<readonly number[] | null>(null);
  if (list.data && !order) setOrder(list.data.toSorted((a, b) => Number(on(b.id)) - Number(on(a.id))).map((s) => s.id));
  /** 이 브라우저의 전략으로 켠 것이 아닌 것. 다른 곳에서 켰거나 그 전략을 지웠다 */
  const others = entries?.filter((e) => !list.data?.some((row) => row.id === e.owner?.id)).length ?? 0;

  return (
    <>
      <header className={styles.head}>
        <h2>내 전략</h2>
        <ButtonLink to="/strategies?new=blank" size="s" icon="plus" onClick={onGo}>새 전략</ButtonLink>
      </header>
      <Loaded from={list} skeleton={<Bones />}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty icon="book" title="아직 전략이 없어요" text="새 전략을 누르고 원하는 조건을 말로 적어 보세요." />
          ) : (
            <ul className={styles.rows}>
              {keepOrder(rows, order ?? []).map((row) => (
                <Row key={row.id} row={row} on={liveOf(entries, row.id) !== undefined} onGo={onGo} />
              ))}
            </ul>
          )
        }
      </Loaded>
      <p className={styles.foot}>
        {others > 0 && <><Link to="/runs" onClick={onGo}>내 전략이 아닌 것 {others}개가 서버에 켜져 있어요. 보러 가기</Link><br /></>}
        {PAPER_NOTE}
      </p>
    </>
  );
}

const Row = ({ row, on, onGo }: { row: Strategy; on: boolean; onGo: () => void }) => (
  <li className={styles.row}>
    <Link to={`/strategies/${row.id}`} className={cx(styles.name, 'ellipsis')} onClick={onGo}>{row.name}</Link>
    <LiveLamp row={row} className={styles.switch} />
    <span className={cx(styles.line, 'ellipsis')}><StrategyLine row={row} /></span>
    {on && (
      <Link to={livePath(row.id)} aria-label={`${row.name} 실행 상황`} className={styles.live} onClick={onGo}>실행 상황</Link>
    )}
  </li>
);

const Bones = () => (
  <div className={styles.bones}>
    {[0, 1, 2].map((i) => (
      <Skeleton key={i} height={44} />
    ))}
  </div>
);
