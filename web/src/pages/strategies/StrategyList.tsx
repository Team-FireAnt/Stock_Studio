import { useMemo, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { Strategy, StrategyExample } from '../../api/types';
import { PAPER_NOTE } from '../../parts/lamps';
import { StrategyLamp } from '../../parts/StrategyLamp';
import { StrategyLine } from '../../parts/StrategyLine';
import { keepOrder } from '../../state/names';
import { useStore } from '../../state/store';
import type { useStrategyList } from '../../state/strategies';
import { Button, cx, Empty, IconButton, Loaded, Menu, Skeleton, TextField, type MenuItem } from '../../ui';
import type { Act } from './ActDialog';
import { examples } from './examples';
import type { StrategyFile } from './file';
import { openedFile } from './strategies';
import styles from './StrategyList.module.css';

/** 이보다 많으면 찾기 칸이 나온다 */
const MANY = 8;

export interface StrategyListProps {
  from: ReturnType<typeof useStrategyList>;
  /** 열어 둔 전략 */
  current: number | null;
  /** 비우면 빈 전략 */
  onNew: (example?: StrategyExample) => void;
  onCopy: (row: Strategy) => void;
  onAct: (act: Act) => void;
  /** 목록에서 하나를 골랐을 때 */
  onPick: () => void;
}

/** 내 전략. 누르면 열리고, 등을 눌러 켜고 끈다. 새로 만들거나 이름을 바꾸고 지운다 */
export function StrategyList({ from, current, onNew, onCopy, onAct, onPick }: StrategyListProps) {
  const { data: ready, error: failed } = examples.use();
  const again: MenuItem = {
    label: '예제 다시 불러오기', hint: '불러오지 못했어요', icon: 'refresh', onSelect: () => void examples.reload(),
  };
  const [query, setQuery] = useState('');
  const word = query.trim().toLowerCase();
  const order = useRef<number[]>([]);
  const rows = useMemo(() => {
    const kept = keepOrder(from.data ?? [], order.current);
    order.current = kept.map((s) => s.id);
    return kept;
  }, [from.data]);
  const count = rows.length;
  const shown = rows.filter((s) => s.name.toLowerCase().includes(word));
  return (
    <div className={styles.box}>
      <div className={styles.head}>
        <h2>내 전략</h2>
        <Menu
          label="새 전략" align="end"
          trigger={(p) => <Button {...p} size="s" icon="plus">새 전략</Button>}
          items={[
            { label: '빈 전략', icon: 'plus', onSelect: () => onNew() },
            'line',
            ...(ready ?? []).map((e): MenuItem => ({ label: e.name, hint: e.about, onSelect: () => onNew(e) })),
            ...(!ready && failed ? [again] : []),
          ]}
        />
      </div>
      {count > MANY && (
        <TextField
          label="전략 찾기" hideLabel size="s" type="search" placeholder="이름으로 찾기" className={styles.search}
          value={query} onChange={setQuery}
        />
      )}
      <div className={styles.scroll}>
        <Loaded from={from} skeleton={<Bones />}>
          {() =>
            count === 0 ? (
              <Empty icon="book" title="아직 전략이 없어요" text="새 전략을 누르고 빈 전략이나 예제로 시작해 보세요." />
            ) : shown.length === 0 ? (
              <Empty title="그런 이름의 전략이 없어요" action={<Button size="s" onClick={() => setQuery('')}>모두 보기</Button>} />
            ) : (
              <ul>
                {shown.map((row) => (
                  <li key={row.id} className={cx(styles.row, row.id === current && styles.current)}>
                    <Link
                      to={`/strategies/${row.id}`} className={cx(styles.name, 'ellipsis')} onClick={onPick}
                      aria-current={row.id === current ? 'page' : undefined}
                    >
                      {row.name}
                    </Link>
                    <Menu
                      label={`${row.name} 메뉴`} align="end"
                      trigger={(p) => (
                        <IconButton {...p} icon="more" size="s" label={`${row.name} 더 보기`} className={styles.more} />
                      )}
                      items={[
                        { label: '이름 바꾸기', icon: 'pencil', onSelect: () => onAct({ kind: 'rename', row }) },
                        { label: '복제', icon: 'copy', onSelect: () => onCopy(row) },
                        { label: '차트 공유하기', icon: 'share', onSelect: () => onAct({ kind: 'share', row }) },
                        'line',
                        { label: '지우기', icon: 'trash', danger: true, onSelect: () => onAct({ kind: 'remove', row }) },
                      ]}
                    />
                    <div className={styles.state}>
                      <StrategyLamp row={row} />
                      <span className="ellipsis"><State row={row} /></span>
                    </div>
                  </li>
                ))}
              </ul>
            )
          }
        </Loaded>
      </div>
      <p className={styles.foot}>{PAPER_NOTE}</p>
    </div>
  );
}

/** 등 옆의 한 줄. 저장하지 못한 것이 있으면 그것이 먼저다 */
function State({ row }: { row: Strategy }) {
  const file = openedFile(row.id);
  return file ? <Unsaved file={file} row={row} /> : <StrategyLine row={row} />;
}

function Unsaved({ file, row }: { file: StrategyFile; row: Strategy }) {
  const { error, theirs } = useStore(file.state);
  return error || theirs !== null ? <b className={styles.bad}>저장 안 됨</b> : <StrategyLine row={row} />;
}

const Bones = () => (
  <>
    {[70, 90, 60, 80].map((width, i) => (
      <div key={i} className={styles.bone}>
        <Skeleton width={`${width}%`} height={15} />
        <Skeleton width={70} height={24} />
      </div>
    ))}
  </>
);
