import { useRef, type ComponentProps, type KeyboardEvent } from 'react';
import type { RankRow, RankSort } from '../../api/types';
import { useHas } from '../../state/status';
import { Help, Table, Th } from '../../ui';
import { metricOf } from './metric';
import { useNearbyQuotes } from './quotes';
import styles from './RankTable.module.css';
import { BoneRow, StockRow } from './StockRow';
import column from './StockRow.module.css';
import { useFold } from './useFold';

interface RankTableProps extends ComponentProps<'table'> {
  rows: readonly RankRow[];
  sort: RankSort;
  /** 펼친 종목의 코드 */
  open: string | null;
  onOpen: (next: { open: string | null }) => void;
}

/** 순위 표. 줄의 순서는 부르는 쪽이 정하고, 여기서는 보이는 줄의 시세를 듣고 한 줄씩 펼친다 */
export function RankTable({ rows, sort, open, onOpen, ...rest }: RankTableProps) {
  const table = useRef<HTMLTableElement>(null);
  useNearbyQuotes(table, rows.map((r) => r.symbol));
  const toggle = useFold(table, open, onOpen);

  function onKeyDown(e: KeyboardEvent<HTMLTableElement>) {
    if (e.key !== 'Escape' || open === null) return moveOver(e);
    e.currentTarget.querySelector<HTMLElement>('[aria-expanded=true]')?.focus();
    toggle(open, false);
  }
  return (
    <Table {...rest} ref={table} label="종목 순위" sticky hover className={styles.table} onKeyDown={onKeyDown}>
      <Head sort={sort} />
      <tbody>
        {rows.map((r, i) => (
          <StockRow
            key={r.symbol} row={r} rank={sort === 'watch' ? null : i + 1} sort={sort}
            open={r.symbol === open} onToggle={toggle}
          />
        ))}
      </tbody>
    </Table>
  );
}

/** 처음 읽는 동안. 머리와 줄의 크기가 진짜와 같다 */
export const RankBones = ({ sort }: { sort: RankSort }) => (
  <Table label="종목 순위를 읽는 중" aria-busy sticky className={styles.table}>
    <Head sort={sort} />
    <tbody>{Array.from({ length: 12 }, (_, i) => <BoneRow key={i} />)}</tbody>
  </Table>
);

/** '함께 있던 일'의 뜻. 표 머리가 보이지 않는 좁은 화면에서는 RankPanel 이 표 위에 적는다 */
export function useLooked(): string {
  const found = useHas('news') ? '공시, 테마, 뉴스를 찾아봐요.' : '테마를 찾아봐요. 공시와 뉴스는 시세 서버가 아직 주지 않아요.';
  return `2% 넘게 움직인 종목만 그날의 ${found}\n주가가 움직인 까닭이라는 뜻은 아니에요.`;
}

function Head({ sort }: { sort: RankSort }) {
  const { label, help } = metricOf(sort);
  const looked = useLooked();
  return (
    <thead>
      <tr className={column.head}>
        <Th className={column.star}>관심</Th>
        <Th className={column.rank}>{sort !== 'watch' && '순위'}</Th>
        <Th className={column.stock}>종목</Th>
        <Th num className={column.price}>현재가</Th>
        <Th num className={column.change} sort={sort === 'up' ? 'desc' : sort === 'down' ? 'asc' : null}>등락률</Th>
        <Th num className={column.metric}>{help ? <Term text={help}>{label}</Term> : label}</Th>
        <Th className={column.flow}>하루 흐름</Th>
        <Th className={column.reason}><Term text={looked}>함께 있던 일</Term></Th>
        <Th className={column.more}><span className="sr-only">펼치기</span></Th>
      </tr>
    </thead>
  );
}

/** 낱말은 버튼 밖에 둔다. 좁은 화면에서는 머리를 화면 낭독기만 읽으므로, 낱말만 남고 보이지 않는 버튼은 사라져야 한다 */
const Term = ({ text, children }: { text: string; children: string }) => (
  <span className={styles.term}>{children}<Help text={text} label={`${children} 설명`} /></span>
);

/** 위아래 화살표로 줄을 옮겨 다닌다. 초점은 옆 줄의 같은 열로 가고, 그 칸에 누를 것이 없으면 펼치기 버튼으로 간다 */
function moveOver(e: KeyboardEvent<HTMLTableElement>) {
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
  const at = e.target as Element;
  const from = at.closest<HTMLTableRowElement>('tr[data-symbol]');
  if (!from) return; // 펼친 내용 안에서는 차트가 화살표를 쓴다
  const lines = [...e.currentTarget.querySelectorAll<HTMLTableRowElement>('tr[data-symbol]')];
  const to = lines[lines.indexOf(from) + (e.key === 'ArrowDown' ? 1 : -1)];
  if (!to) return;
  e.preventDefault();
  const same = to.cells[at.closest('td')!.cellIndex]!.querySelector<HTMLElement>('a, button');
  (same ?? to.querySelector<HTMLElement>('[aria-expanded]'))!.focus();
}
