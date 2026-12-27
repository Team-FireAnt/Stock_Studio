import { Suspense, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { Navigate, useParams } from 'react-router';
import type { ApiError } from '../api/client';
import type { StockDetail } from '../api/types';
import { num } from '../format';
import { lazyFile } from '../shell/lazyFile';
import { openSearch } from '../state/search';
import { useStatus } from '../state/status';
import { useTitle } from '../state/title';
import { Button, ButtonLink, Empty, ErrorBox, Page, Panel, Skeleton } from '../ui';
import { CommunityTab } from './stock/community/CommunityTab';
import { FlowTab } from './stock/FlowTab';
import { Header } from './stock/Header';
import { InfoTab } from './stock/InfoTab';
import { NewsTab } from './stock/NewsTab';
import { TradeBones, TradeTab } from './stock/TradeTab';
import { useDetail } from './stock/useDetail';
import styles from './Stock.module.css';

/** 분석 탭은 처음 열 때 읽는다 */
const Analysis = lazyFile(() => import('./stock/Analysis'));

const TABS = [
  { path: '', label: '차트·주문' },
  { path: 'info', label: '종목 정보' },
  { path: 'news', label: '뉴스·공시' },
  { path: 'flow', label: '거래 현황' },
  { path: 'analysis', label: '분석' },
  { path: 'community', label: '커뮤니티' },
];
/** 시세가 없는 종목에서도 볼 것이 있는 탭. 커뮤니티는 언제나 열린다 */
const WITHOUT_PRICES = ['info', 'news'];

/** 종목 화면. 탭마다 주소가 있다 */
export default function Stock() {
  const { symbol = '', tab = '' } = useParams();
  const { data: stock, error, reload } = useDetail(symbol);
  const [editing, setEditing] = useState(''); // 패널을 고치고 있는 종목
  const edit = useRef<HTMLButtonElement>(null);
  if (editing && (tab || editing !== symbol)) setEditing(''); // 다른 탭이나 종목으로 옮기면 편집도 끝난다
  useTitle(stock && (stock.price === null ? stock.name : `${stock.name} ${num(stock.price)}`));
  if (!TABS.some((t) => t.path === tab)) return <Navigate to={`/stock/${symbol}`} replace />;

  // 커뮤니티는 시세 DB 를 읽지 않는다. 시세를 읽지 못해도 글은 읽고 쓸 수 있게 둔다
  const away = !stock && error && error.status !== 404 && <Panel><ErrorBox error={error} onRetry={reload} /></Panel>;
  if (tab === 'community' && (stock || away)) {
    return (
      <Page title={stock?.name ?? '종목'} hideTitle className={styles.page}>
        {stock ? <Header stock={stock} tabs={TABS} /> : away}
        <CommunityTab symbol={symbol} />
      </Page>
    );
  }
  if (!stock) return error ? <Failed error={error} onRetry={reload} /> : <Loading trade={!tab} />;
  const quiet = !stock.has_data && !WITHOUT_PRICES.includes(tab);
  function done() {
    flushSync(() => setEditing(''));
    edit.current?.focus({ preventScroll: true });
  }
  const action = !tab && !quiet && (
    <Button
      ref={edit} size="s" icon="layout-3" aria-pressed={!!editing}
      onClick={editing ? done : () => setEditing(symbol)}
    >
      패널 편집
    </Button>
  );
  return (
    <Page title={stock.name} hideTitle className={styles.page}>
      <Header stock={stock} tabs={TABS} action={action} />
      {quiet ? <NoPrices /> : <Tab name={tab} stock={stock} onDone={editing ? done : undefined} />}
    </Page>
  );
}

function Tab({ name, stock, onDone }: { name: string; stock: StockDetail; onDone?: () => void }) {
  switch (name) {
    case 'info':
      return <InfoTab stock={stock} />;
    case 'news':
      return <NewsTab stock={stock} />;
    case 'flow':
      return <FlowTab stock={stock} />;
    case 'analysis':
      return <Suspense fallback={<Reading />}><Analysis symbol={stock.symbol} /></Suspense>;
    default:
      return <TradeTab key={stock.symbol} stock={stock} onDone={onDone} />;
  }
}

const Find = () => <Button icon="search" onClick={openSearch}>종목 찾기</Button>;

/** 이름과 전일 종가만 아는 종목 */
function NoPrices() {
  const status = useStatus();
  const text = status && (status.mode === 'sample'
    ? `지금 읽는 파일에는 ${num(status.symbols)}종목의 1분봉만 들어 있어요.`
    : `지금은 거래가 많은 ${num(status.symbols)}종목의 체결과 호가만 모으고 있어요.`);
  return (
    <Panel>
      <Empty
        icon="chart" title="시세가 없는 종목이에요" text={text}
        action={<><Find /><ButtonLink to="/">시세가 있는 종목 보기</ButtonLink></>}
      />
    </Panel>
  );
}

const Failed = ({ error, onRetry }: { error: ApiError; onRetry: () => void }) => (
  <Page title="종목" hideTitle className={styles.page}>
    <Panel>
      {error.status === 404
        ? <Empty icon="search" title={error.message} action={<Find />} />
        : <ErrorBox error={error} onRetry={onRetry} />}
    </Panel>
  </Page>
);

const Loading = ({ trade }: { trade: boolean }) => (
  <Page title="종목" hideTitle className={styles.page}>
    <div className={styles.head}>
      <Skeleton width={40} height={40} round />
      <Skeleton width={110} height={40} />
      <Skeleton width={140} height={40} />
    </div>
    {trade ? <TradeBones /> : <Reading />}
  </Page>
);

const Reading = () => (
  <Panel>
    <Skeleton height={420} />
  </Panel>
);
