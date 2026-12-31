import { Suspense, useEffect, useMemo, useState, type ReactNode } from 'react';
import { stocksOf } from '../../api/compile';
import { kindWord } from '../../api/liveStrategy';
import { epochOf } from '../../api/market';
import { runOf } from '../../api/strategyResult';
import type { Epoch, StockRef } from '../../api/types';
import { Chart, useCandles } from '../../chart';
import { hm, mdhm, NONE, num, pct, won } from '../../format';
import { DrawingLegend } from '../../parts/DrawingLegend';
import { Missing } from '../../parts/Missing';
import { OrderTable } from '../../parts/OrderTable';
import marks from '../../parts/orders.module.css';
import { SIDE } from '../../parts/orders';
import { Bulb } from '../../parts/StrategyLamp';
import { TradeTable } from '../../parts/TradeTable';
import { averagePrice } from '../../parts/trades';
import { lazyFile } from '../../shell/lazyFile';
import { serverNow } from '../../state/clock';
import { isOn, live, type LiveEntry } from '../../state/liveStrategies';
import { toastError } from '../../state/toast';
import { Button, Change, Dialog, Empty, Panel, Select, Skeleton, StockLink, Table, Tabs, Td, Th } from '../../ui';
import { axisOf, pointsOf } from '../backtests/curve';
import { EquityChart } from '../backtests/EquityChart';
import code from './CodeDialog.module.css';
import styles from './LiveScreen.module.css';
import { isStalled, lightOfLive, liveViewOf, noteOf, type LiveView } from './liveView';
import bar from './RunHeader.module.css';

const CodeEditor = lazyFile(async () => ({ default: (await import('../../editor/CodeEditor')).CodeEditor }));

export interface LiveScreenProps {
  entry: LiveEntry;
  /** 무엇을 켠 것인지. 전략의 이름 */
  title: ReactNode;
  /** 끄기 옆에 더 놓을 버튼 */
  actions?: ReactNode;
}

type Tab = 'orders' | 'holdings' | 'trades' | 'equity';

/** 시세가 오지 않아 판단이 멈춰 있는지. 5초마다 다시 보고, 답이 바뀔 때만 화면을 다시 그린다 */
function useStalled(on: boolean, judged: Epoch | null): boolean {
  const [stalled, setStalled] = useState(() => isStalled(on, judged, serverNow()));
  useEffect(() => {
    const look = () => setStalled(isStalled(on, judged, serverNow()));
    look();
    const timer = setInterval(look, 5_000);
    return () => clearInterval(timer);
  }, [on, judged]);
  return stalled;
}

/**
 * 켜 둔 전략 하나의 실행 상황(#115): 차트에 그린 것, 주문과 체결, 기다리는 주문, 평가 금액.
 * 시세 서버가 준 것만 보여 준다. 조건마다의 값처럼 주지 않는 것은 없다고 적는다.
 */
export function LiveScreen({ entry, title, actions }: LiveScreenProps) {
  const { request, kind } = entry;
  const stocks = useStocks(request.codes, request.leader);
  const names = useMemo(() => new Map(stocks.map((s) => [s.symbol, s.name])), [stocks]);
  const view = useMemo(() => liveViewOf(entry, (symbol) => names.get(symbol) ?? symbol), [entry, names]);
  const [tab, setTab] = useState<Tab>('orders');
  const [showCode, setShowCode] = useState(false);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const on = isOn(entry);
  const { look, word } = lightOfLive(entry, busy ? '끄는 중' : undefined);
  const last = entry.result.equity?.at(-1)?.bar_close_time;
  const judged = last ? epochOf(last) : null;
  const stalled = useStalled(on, judged);

  async function turnOff() {
    setAsking(false);
    setBusy(true);
    await live.stop(entry.id).catch(toastError);
    setBusy(false);
  }

  return (
    <>
      <Panel flush aria-label="실행 상태">
        <div className={bar.bar}>
          <div className={bar.lead}>
            <p className={styles.title}>{title}</p>
            <p className={styles.sub}>{kindWord(kind)} · {mdhm(entry.started)}에 켬</p>
          </div>
          <div className={bar.judged}>
            {judged !== null && (stalled || !on) && <span className={bar.stopped}>멈춘 시각</span>}
            <time className={bar.clock} aria-label="마지막으로 판단한 봉이 끝난 시각">{judged !== null ? hm(judged) : NONE}</time>
          </div>
          <div className={bar.status}>
            <span className={bar.state}><span className={styles.state}><Bulb look={look} />{word}</span></span>
            {entry.error ? (
              <p role="alert" className={bar.error}>
                {entry.error.message} {on ? '몇 초 뒤에 다시 물어요.' : <Button size="s" onClick={() => void live.restore()}>다시 시도</Button>}
              </p>
            ) : stalled && judged !== null ? (
              <p role="status" className={bar.stalled}>시세가 {hm(judged)}부터 오지 않아요. 새 봉이 오면 다시 판단해요.</p>
            ) : (
              <p role="status" className={bar.note}>{noteOf(entry)}</p>
            )}
          </div>
          {kind === 'trade' && <Money view={view} />}
          <div className={bar.actions}>
            {actions}
            <Button size="s" icon="code" onClick={() => setShowCode(true)}>코드</Button>
            {on && <Button size="s" kind="danger" busy={busy} onClick={() => setAsking(true)}>끄기</Button>}
          </div>
        </div>
        <p className={styles.stocks}>
          {kind === 'trade' ? '사고파는 종목' : '보는 종목'} <b>{request.codes.map((c) => names.get(c) ?? c).join(', ')}</b>
          {request.leader && <> · 기준 종목 <b>{names.get(request.leader) ?? request.leader}</b></>}
          {kind === 'trade' && <> · 시작 금액 <b>{won(request.cash)}</b> · 수수료 <b>{request.fee_pct}%</b> · 세금 <b>{request.tax_pct}%</b></>}
        </p>
      </Panel>

      <div className={styles.grid}>
        {stocks.length > 0 ? <LiveChart entry={entry} view={view} stocks={stocks} /> : <Panel className={styles.charts}><Skeleton height="100%" /></Panel>}
        <div className={styles.side}>
          {kind === 'trade' && (
            <Panel title="기다리는 주문" sub="다음 봉의 시가에 체결돼요" flush>
              <Pending view={view} on={on} />
            </Panel>
          )}
          <Panel title="알림" sub={view.signals.length > 0 && `${num(view.signals.length)}번`} flush className={styles.signals}>
            {view.signals.length === 0 ? (
              <Empty title="알린 것이 없어요" text="코드가 알리기로 한 조건이 맞으면 여기에 쌓여요." />
            ) : (
              <ol className={styles.list} tabIndex={0} aria-label="알림">
                {view.signals.map((s, i) => (
                  <li key={`${s.t} ${s.symbol} ${i}`}>
                    <time>{hm(s.t)}</time>
                    <p><b>{s.name}</b> {s.text}</p>
                  </li>
                ))}
              </ol>
            )}
          </Panel>
          <Panel title="조건별 신호등">
            <Missing what="조건마다의 값" text="켜 둔 전략의 조건이 지금 맞는지는 시세 서버가 아직 주지 않아요." />
          </Panel>
        </div>
        <Panel flush aria-label="거래 기록" className={styles.ledger}>
          <Tabs
            label="거래 기록" value={tab} onChange={setTab} className={styles.tabs}
            tabs={[
              { value: 'orders', label: '주문·체결', count: view.orders.length },
              { value: 'holdings', label: '보유', count: view.holdings.length },
              { value: 'trades', label: '끝난 거래', count: view.trades.length },
              { value: 'equity', label: '평가 금액' },
            ]}
          >
            {tab === 'orders' && (
              <OrderTable
                orders={view.orders}
                empty={
                  kind === 'trade' ? (
                    <Empty title="주문이 없어요" text="켠 뒤에 끝난 봉에서 조건이 맞으면 주문을 내요." />
                  ) : (
                    <Empty title="사고팔지 않는 전략이에요" text="차트에 그리거나 알리기만 하는 코드라서 주문을 내지 않아요." />
                  )
                }
              />
            )}
            {tab === 'holdings' && <Holdings view={view} />}
            {tab === 'trades' && (
              <TradeTable trades={view.trades} empty={<Empty title="끝난 거래가 없어요" text="산 종목을 팔면 한 건이 돼요." />} />
            )}
            {tab === 'equity' && <Equity view={view} cash={request.cash} />}
          </Tabs>
        </Panel>
      </div>

      <Dialog open={showCode} onClose={() => setShowCode(false)} title="켤 때의 코드" size="l">
        <p className={code.note}>전략을 켤 때의 코드예요. 그 뒤에 고친 것은 끄고 다시 켜야 쓰여요.</p>
        <div className={code.code}>
          <Suspense fallback={<Skeleton height="100%" />}>
            {showCode && <CodeEditor source={request.source} readOnly />}
          </Suspense>
        </div>
      </Dialog>
      <Dialog
        open={asking} onClose={() => setAsking(false)} title="전략을 끌까요?" size="s" className={styles.off}
        footer={
          <>
            <Button onClick={() => setAsking(false)}>취소</Button>
            <Button kind="danger" onClick={() => void turnOff()}>끄기</Button>
          </>
        }
      >
        <p>더 판단하지 않고, 체결을 기다리던 주문은 취소돼요.</p>
        <p>지금까지의 결과는 {kindWord(kind)}을 새로 켤 때까지 볼 수 있어요. 다시 켜면 처음 금액으로 새로 시작해요.</p>
      </Dialog>
    </>
  );
}

/** 종목의 이름. 사고파는 종목이 먼저고 기준 종목이 뒤다. 읽는 동안에는 비어 있다 */
function useStocks(codes: readonly string[], leader: string | null): StockRef[] {
  const key = [...new Set([...codes, ...(leader ? [leader] : [])])].join(',');
  const [stocks, setStocks] = useState<StockRef[]>([]);
  useEffect(() => {
    let left = false;
    void stocksOf(key.split(',')).then((list) => !left && setStocks(list));
    return () => void (left = true);
  }, [key]);
  return stocks;
}

/** 서버가 준 평가 금액과 수익률. 아직 끝난 봉이 없으면 비어 있다 */
const Money = ({ view }: { view: LiveView }) => (
  <dl className={bar.money}>
    <div>
      <dt>평가 금액</dt>
      <dd>{won(view.value)}</dd>
    </div>
    <div>
      <dt>시작 금액과 견준 손익</dt>
      <dd>{view.pnl === null ? NONE : <Change pct={view.pnl_pct} amount={view.pnl} />}</dd>
    </div>
    <div>
      <dt>판 주식 수익률 · 거래</dt>
      <dd>{pct(view.sold_pct)} · {view.trade_count === null ? NONE : `${num(view.trade_count)}번`}</dd>
    </div>
  </dl>
);

function LiveChart({ entry, view, stocks }: { entry: LiveEntry; view: LiveView; stocks: readonly StockRef[] }) {
  const [picked, setPicked] = useState<string | null>(null);
  const lately = view.orders.at(-1)?.symbol; // 고르지 않았으면 마지막으로 주문한 종목을 따라간다
  const stock = stocks.find((s) => s.symbol === (picked ?? lately)) ?? stocks[0]!;
  const { bars, prevClose, live: forming, loading, error, reload, loadOlder } = useCandles(stock.symbol, '1m', { hours: 'all' });
  const drawings = useMemo(() => runOf(entry.result, bars).drawings, [entry.result, bars]);
  return (
    <Panel flush aria-label={`${stock.name} 차트`} className={styles.charts}>
      <header className={styles.chartHead}>
        {stocks.length > 1 ? (
          <Select
            label="차트에 볼 종목" hideLabel size="s" value={stock.symbol} onChange={setPicked}
            options={stocks.map((s) => ({ value: s.symbol, label: s.name }))}
          />
        ) : (
          <StockLink stock={stock} mark={0} className={styles.name} />
        )}
        <div className={styles.legend}>
          <DrawingLegend drawings={drawings} symbol={stock.symbol} orders={view.orders} onLine={() => {}} />
        </div>
      </header>
      <div className={styles.canvas}>
        <Chart
          symbol={stock.symbol} name={stock.name} tf="1m" bars={bars} prevClose={prevClose} live={forming} hideName
          drawings={drawings} orders={view.orders} loading={loading} error={error} onRetry={reload} onNeedOlder={loadOlder}
        />
      </div>
    </Panel>
  );
}

function Pending({ view, on }: { view: LiveView; on: boolean }) {
  if (view.pending.length === 0) {
    return <Empty title="기다리는 주문이 없어요" text={on ? '조건이 맞으면 그 봉이 끝날 때 주문을 내요.' : undefined} />;
  }
  return (
    <Table label="기다리는 주문" className={styles.table}>
      <thead>
        <tr>
          <Th>종목</Th>
          <Th>구분</Th>
          <Th num>수량</Th>
          <Th num>주문한 봉의 종가</Th>
        </tr>
      </thead>
      <tbody>
        {view.pending.map((o) => (
          <tr key={o.symbol}>
            <Td><StockLink stock={o} mark={0} /></Td>
            <Td><span className={marks.side} data-side={o.side}>{SIDE[o.side]}</span></Td>
            <Td num>{num(o.quantity)}주</Td>
            <Td num>{won(o.signal_price)}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

/** 체결에서 센 보유 종목. 지금 가격으로 셈한 종목별 평가 손익은 서버가 주지 않아 적지 않는다 */
function Holdings({ view }: { view: LiveView }) {
  if (view.holdings.length === 0) return <Empty title="갖고 있는 종목이 없어요" />;
  return (
    <Table label="보유 종목" className={styles.table}>
      <thead>
        <tr>
          <Th>종목</Th>
          <Th num>수량</Th>
          <Th num>산 가격</Th>
          <Th>처음 산 때</Th>
        </tr>
      </thead>
      <tbody>
        {view.holdings.map((h) => (
          <tr key={h.symbol}>
            <Td><StockLink stock={h} mark={0} /></Td>
            <Td num>{num(h.quantity)}주</Td>
            <Td num>{averagePrice(h.avg_price)}</Td>
            <Td>{mdhm(h.since)}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function Equity({ view, cash }: { view: LiveView; cash: number }) {
  const drawn = useMemo(() => {
    if (view.equity.length === 0) return null;
    const axis = axisOf(view.equity);
    return { axis, points: pointsOf({ equity: view.equity, index: [] }, cash, axis) };
  }, [view.equity, cash]);
  if (!drawn) return <Empty title="아직 평가 금액이 없어요" text="켠 뒤에 1분봉이 끝날 때마다 한 점씩 생겨요." />;
  return (
    <div className={styles.equity}>
      <EquityChart name="켜 둔 전략" axis={drawn.axis} points={drawn.points} trades={view.trades} />
    </div>
  );
}
