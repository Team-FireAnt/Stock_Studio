import type { ReactNode } from 'react';
import { useApi, type ApiState } from '../../api/client';
import type { Disclosure, NewsItem, Profile, StockDetail } from '../../api/types';
import { Missing } from '../../parts/Missing';
import { useDayName, useToday } from '../../state/day';
import { useHas } from '../../state/status';
import { Empty, Icon, Loaded, Panel, Skeleton } from '../../ui';
import { canOpen, filingTime, newsTime } from './news';
import styles from './NewsTab.module.css';

/** 새 소식을 확인하는 간격(ms) */
const EVERY = 60_000;

/** 뉴스·공시 탭 */
export const NewsTab = ({ stock }: { stock: StockDetail }) => (
  <div className={styles.news}>
    {stock.reasons.length > 0 && <Together reasons={stock.reasons} />}
    <Panel title="뉴스"><News stock={stock} /></Panel>
    <Panel title="공시"><Filings stock={stock} /></Panel>
  </div>
);

/** 이 종목의 뉴스. 기사 내용은 옮기지 않고 제목과 원문 링크만 보여 준다 */
export function News({ stock }: { stock: StockDetail }) {
  const today = useToday();
  const known = useHas('news');
  const news = useApi<NewsItem[]>(known ? `/stocks/${stock.symbol}/news` : null, { every: EVERY });
  if (!known) return <Missing what="뉴스" />;
  return (
    <List of="뉴스" from={news} empty={`제목에 ${stock.name} 이름이 있는 기사가 나오면 여기에 쌓여요.`}>
      {(n) => <Item key={n.link} title={n.title} link={n.link} sub={`${n.source} · ${newsTime(n.t, today)}`} />}
    </List>
  );
}

export function Filings({ stock }: { stock: StockDetail }) {
  const today = useToday();
  const known = useHas('filings');
  const filings = useApi<Disclosure[]>(known ? `/stocks/${stock.symbol}/disclosures` : null, { every: EVERY });
  const of = useApi<Profile>(known ? `/stocks/${stock.symbol}/profile` : null).data?.of;
  if (!known) return <Missing what="공시" />;
  return (
    <>
      {/* 우선주의 공시는 보통주 이름으로 나온다 */}
      {of && !!filings.data?.length && <p className={styles.sub}>우선주라서 {of.name} 이름으로 나온 공시예요</p>}
      <List of="공시" from={filings} empty="회사가 공시를 내면 여기에 쌓여요.">
        {(d) => (
          <Item key={d.rcept_no} title={d.title} link={d.link} sub={`${d.filer} · ${filingTime(d.day, d.t, today)}`} />
        )}
      </List>
    </>
  );
}

/** 그날 이 종목과 업종에 있던 일. 주가가 움직인 까닭으로 읽히지 않게 적는다 */
const Together = ({ reasons }: { reasons: StockDetail['reasons'] }) => (
  <Panel title={`${useDayName().on} 함께 있던 일`} sub="주가와 관계가 있는지는 알 수 없어요" className={styles.together}>
    <ul className={styles.reasons}>
      {reasons.map((r, i) => (
        <li key={i}>
          <span className={styles.kind}>{r.label}</span>
          {canOpen(r.link) ? <a href={r.link} target="_blank" rel="noreferrer">{r.text}</a> : r.text}
        </li>
      ))}
    </ul>
  </Panel>
);

interface ListProps<T> {
  of: '뉴스' | '공시';
  from: ApiState<T[]>;
  /** 하나도 없을 때의 한 문장 */
  empty: string;
  children: (item: T) => ReactNode;
}

const List = <T,>({ of, from, empty, children }: ListProps<T>) => (
  <Loaded from={from} skeleton={<Bones />}>
    {(items) => (
      items.length === 0
        ? <Empty icon="document" title={`모아 둔 ${of}가 없어요`} text={empty} />
        : <ul className={styles.list}>{items.map(children)}</ul>
    )}
  </Loaded>
);

function Item({ title, link, sub }: { title: string; link: string; sub: string }) {
  const open = canOpen(link);
  const body = (
    <>
      <span className={styles.title}>
        {title}
        {open && <Icon name="external" size={14} label="새 창에서 열기" />}
      </span>
      <span className={styles.sub}>{sub}</span>
    </>
  );
  return (
    <li>
      {open
        ? <a href={link} target="_blank" rel="noreferrer" className={styles.item}>{body}</a>
        : <div className={styles.item}>{body}</div>}
    </li>
  );
}

const Bones = () => (
  <div className={styles.bones}>
    {Array.from({ length: 9 }, (_, i) => <Skeleton key={i} height={40} />)}
  </div>
);
