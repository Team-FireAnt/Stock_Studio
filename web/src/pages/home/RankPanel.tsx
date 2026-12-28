import { useEffect, useRef } from 'react';
import type { Ranking, RankSort, Theme } from '../../api/types';
import { num } from '../../format';
import { Unopened } from '../../parts/Missing';
import { useHas, useLink, useStatus } from '../../state/status';
import { useWatchlist } from '../../state/watchlist';
import { Button, ChipButton, Empty, ErrorBox, Help, Icon, Panel } from '../../ui';
import { freshness } from './dayNote';
import { FilterBar } from './FilterBar';
import styles from './RankPanel.module.css';
import { RankBones, RankTable, useLooked } from './RankTable';
import { useInside, useSteady } from './steady';
import { EVERY_S, useRanking } from './useRanking';
import { describeFilters, SORTS, type View } from './view';

interface RankPanelProps {
  view: View;
  /** 언제나 같은 함수여야 한다 */
  change: (next: Partial<View>) => void;
  themes: readonly Theme[];
}

/** 무엇이 움직이는지. 기준을 고르고, 조건으로 거르고, 한 종목씩 펼쳐 본다 */
export function RankPanel({ view, change, themes }: RankPanelProps) {
  const { sort, filters, open } = view;
  const { ranking, scope, waiting, error, reload } = useRanking(view);
  const [held, inside] = useInside();
  const rows = useSteady(ranking?.rows ?? NO_ROWS, symbolOf, held, scope);
  const clear = <Button size="s" onClick={() => change({ filters: {} })}>조건 모두 빼기</Button>;

  function body() {
    if (error?.status === 404) return <Empty icon="filter" title={error.message} action={clear} />; // 없는 테마가 적힌 주소
    if (error) return <ErrorBox error={error} onRetry={reload} />;
    if (!ranking) return <RankBones sort={sort} />;
    if (rows.length > 0) {
      return (
        <div className={styles.table} data-waiting={waiting || undefined}>
          <RankTable {...inside} rows={rows} sort={ranking.sort} open={open} onOpen={change} />
        </div>
      );
    }
    if (ranking.at === null && sort !== 'watch') return <Unopened />; // 정규장이 처음 열리기 전. 관심 종목은 그때도 보인다
    if (Object.keys(filters).length > 0) {
      return <Empty icon="filter" title="조건에 맞는 종목이 없어요" text={describeFilters(filters)} action={clear} />;
    }
    return <Nothing sort={sort} onBack={() => change({ sort: 'value' })} />;
  }
  return (
    <Panel flush aria-label="종목 순위">
      <div className={styles.tools}>
        <Sorts sort={sort} onChange={(next) => change({ sort: next, open: null })} />
        {ranking && !error && <Freshness ranking={ranking} count={rows.length} held={held} />}
        <FilterBar filters={filters} themes={themes} onChange={(next) => change({ filters: next, open: null })} />
      </div>
      {body()}
      {sort === 'watch' && <FollowStars onChange={reload} />}
    </Panel>
  );
}

const NO_ROWS: never[] = [];
const symbolOf = (row: { symbol: string }) => row.symbol;

function Sorts({ sort, onChange }: { sort: RankSort; onChange: (next: RankSort) => void }) {
  const strip = useRef<HTMLDivElement>(null);
  // 휴대전화에서는 한 줄을 옆으로 넘기므로, 고른 것이 화면 밖에 있지 않게 한다
  useEffect(() => {
    const box = strip.current!;
    const chosen = box.querySelector('[aria-pressed=true]')!.parentElement!;
    box.scrollLeft = chosen.offsetLeft - (box.clientWidth - chosen.offsetWidth) / 2;
  }, [sort]);
  return (
    <div ref={strip} role="group" aria-label="순위 기준" className={styles.sorts}>
      {(Object.keys(SORTS) as RankSort[]).map((key) => (
        <ChipButton key={key} selected={key === sort} data-tip={SORTS[key].about} onClick={() => onChange(key)}>
          {SORTS[key].label}
        </ChipButton>
      ))}
    </div>
  );
}

interface FreshnessProps {
  ranking: Ranking;
  /** 표에 보이는 종목 수. 순서를 멈춘 동안에는 새로 읽은 것과 다를 수 있다 */
  count: number;
  held: boolean;
}

/** 몇 종목이 남았고, 숫자와 순서가 언제 것인지. 서버의 상태가 올 때마다 혼자 다시 그린다 */
function Freshness({ ranking: { day, at, sort, total }, count, held }: FreshnessProps) {
  const link = useLink();
  const status = useStatus();
  const fresh = status && at !== null ? freshness({ ...status, day }, link, at) : null;
  const looked = useLooked();
  const known = useHas('trades'); // 1분봉만 있으면 값이 1분에 한 번 바뀐다
  const mine = sort === 'watch'; // 내가 고른 종목이라, 전체 가운데 몇인지도 바뀌는 순서도 뜻이 없다
  return (
    <p className={styles.fresh}>
      <span role="status">{!mine && count < total && `${num(total)}종목 중 `}{num(count)}종목</span>
      {fresh && <span>{fresh.text}</span>}
      {fresh?.moving && !mine && (
        <span data-tip={held ? '표에서 벗어나면 다시 정렬해요' : undefined}>
          {held && <Icon name="pause" size={14} />}
          {held ? '보는 동안 순서를 멈췄어요' : `순서는 ${known ? `${EVERY_S}초` : '1분'}마다 바뀌어요`}
        </span>
      )}
      <Help text={looked} className={styles.looked}>함께 있던 일</Help>
    </p>
  );
}

/** 거르지 않았는데도 보여 줄 종목이 없을 때 */
function Nothing({ sort, onBack }: { sort: RankSort; onBack: () => void }) {
  const back = <Button size="s" onClick={onBack}>거래대금 순위 보기</Button>;
  const alone = useStatus()?.days.length === 1;
  if (sort === 'watch') return <Empty icon="star" title="관심 종목이 없어요" text="종목 옆의 별을 누르면 여기에 모여요." action={back} />;
  if (sort === 'volume_surge' && alone) {
    return <Empty title="견줄 앞선 거래일이 없어요" text="평소의 거래량을 알아야 셈할 수 있는데, 저장된 시세가 하루뿐이에요." action={back} />;
  }
  return <Empty title={`지금은 ${SORTS[sort].label} 순위에 든 종목이 없어요`} action={back} />;
}

const SAVED_MS = 300; // 별을 누르면 화면이 먼저 바뀐다. 서버에 저장될 때까지 잠깐 기다린다

/** 관심 순위를 보는 동안 다른 곳에서 별을 누르면, 다음 차례를 기다리지 않고 다시 읽는다 */
function FollowStars({ onChange }: { onChange: () => void }) {
  const symbols = useWatchlist().data?.map((q) => q.symbol).join(' ');
  const before = useRef(symbols);
  useEffect(() => {
    if (before.current === symbols) return;
    const known = before.current !== undefined;
    before.current = symbols;
    if (!known) return;
    const timer = setTimeout(onChange, SAVED_MS);
    return () => clearTimeout(timer);
  }, [symbols, onChange]);
  return null;
}
