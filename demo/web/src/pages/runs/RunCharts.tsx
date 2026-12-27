import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Epoch, Position, StrategySymbol } from '../../api/types';
import { Chart, newStudy, useCandles, type Compare } from '../../chart';
import { kstEpoch, num } from '../../format';
import { dealtOn, drawnOn } from '../../parts/drawn';
import { DrawingLegend } from '../../parts/DrawingLegend';
import { Button, Change, Panel, Price, Select, StockLink } from '../../ui';
import { withGrowing, type RunView } from './merge';
import styles from './RunCharts.module.css';
import { isOver, pricedAt } from './words';

export interface RunChartsProps {
  view: RunView;
  market: Compare | undefined;
  /** 고른 주문의 시각. 그 봉으로 옮기고, 없으면 끝난 실행은 그날 하루를 모두 보여 준다 */
  focus: Epoch | null;
  /** 고른 주문에서 하루 전체로 돌아간다 */
  onWhole: () => void;
  /** 차트에 그린 것을 누르면 코드의 그 줄을 보여 준다 */
  onLine: (line: number) => void;
}

const VOLUME = [newStudy('volume')];
/** 차트가 이보다 낮으면(px) 글자와 여백을 줄인 모양으로 그린다 */
const ROOMY = 240;

/** 조건을 보는 종목과 사고파는 종목의 차트를 위아래로 놓는다. 시각이 맞물려 있어 무엇이 먼저였는지 보인다. */
export function RunCharts({ view, market, focus, onWhole, onLine }: RunChartsProps) {
  const { symbols, orders } = view.run;
  const watch = symbols.filter((s) => s.role === 'watch');
  const trade = symbols.filter((s) => s.role === 'trade');
  const lately = orders.at(-1)?.symbol; // 고르지 않았으면 마지막으로 주문한 종목을 따라간다
  const common = { view, market, focus, onLine, lately };
  const back = focus !== null && (
    <Button size="s" className={styles.whole} onClick={onWhole}>하루 전체 보기</Button>
  );
  return (
    <Panel flush aria-label="차트" className={styles.charts}>
      {watch.length > 0 && <OneChart {...common} stocks={watch} volume>{back}</OneChart>}
      {trade.length > 0 && (
        <OneChart {...common} stocks={trade} volume={watch.length === 0}>{watch.length === 0 && back}</OneChart>
      )}
    </Panel>
  );
}

interface OneChartProps extends Omit<RunChartsProps, 'onWhole'> {
  /** 하나를 골라 볼 종목들 */
  stocks: StrategySymbol[];
  /** 마지막으로 주문한 종목 */
  lately: string | undefined;
  /** 거래량 칸을 둘지. 두 차트를 쌓을 때는 위에만 두어 사고파는 종목의 봉을 크게 그린다 */
  volume: boolean;
  /** 차트 위에 띄울 버튼 */
  children: ReactNode;
}

function OneChart({ view, market, focus, onLine, stocks, lately, volume, children }: OneChartProps) {
  const { run, growing } = view;
  const [picked, setPicked] = useState<string | null>(null);
  const [box, roomy] = useRoomy();
  const stock = stocks.find((s) => s.symbol === (picked ?? lately)) ?? stocks[0]!;
  const past = run.mode === 'replay' || isOver(run);
  const candles = useCandles(stock.symbol, '1m', { at: past ? run.clock : null });
  const now = past ? growing[stock.symbol] : undefined;
  const bars = useMemo(() => withGrowing(candles.bars, now), [candles.bars, now]);
  const last = bars.at(-1);
  const open = kstEpoch(run.day, '09:00');
  // 재생을 막 시작했으면 끝난 봉이 어제 것뿐이라 전일 종가를 받지 못한다. 그때는 어제의 마지막 가격이 전일 종가다
  const prevClose = candles.prevClose ?? candles.bars.findLast((b) => b[0] < open)?.[4] ?? null;
  const opened = candles.prevClose !== null || (last !== undefined && last[0] >= open);
  const change = last && opened && prevClose ? (last[4] / prevClose - 1) * 100 : null;
  const held = run.account.positions.find((p) => p.symbol === stock.symbol && p.run_id === run.id);
  const when = pricedAt(run, last?.[0]);
  const drawn = drawnOn(run.drawings, stock.symbol).length + dealtOn(run.orders, stock.symbol).length > 0;

  return (
    <section aria-label={`${stock.name} 차트`} className={styles.one}>
      <header className={styles.head}>
        {stocks.length > 1 ? (
          <Select
            label="차트에 볼 종목" hideLabel size="s" value={stock.symbol} onChange={setPicked}
            options={stocks.map((s) => ({ value: s.symbol, label: s.name }))}
          />
        ) : (
          <StockLink stock={stock} mark={0} className={styles.name} />
        )}
        <Price value={last?.[4]} by={change} unit className={styles.price} />
        <Change pct={change} className={styles.change} />
        {when && <span className={styles.when}>{when}</span>}
        {held && <Held position={held} />}
        {drawn && (
          <div className={styles.legend}>
            <DrawingLegend drawings={run.drawings} symbol={stock.symbol} orders={run.orders} onLine={onLine} />
          </div>
        )}
      </header>
      <div ref={box} className={styles.canvas}>
        <Chart
          symbol={stock.symbol} name={stock.name} tf="1m" bars={bars} prevClose={prevClose} live={candles.live} regular
          since={isOver(run) && focus === null ? open : null}
          cursor={focus && Math.floor(focus / 60) * 60 + 60} sync="run" compact={!roomy} hideName
          studies={volume ? VOLUME : undefined} drawings={run.drawings} orders={run.orders} compare={market}
          loading={candles.loading} error={candles.error} onRetry={candles.reload} onNeedOlder={candles.loadOlder}
        />
        {children}
      </div>
    </section>
  );
}

/** 상자가 큰 차트를 그릴 만큼 높은지. 창의 크기를 따라 바뀐다 */
function useRoomy() {
  const box = useRef<HTMLDivElement>(null);
  const [roomy, setRoomy] = useState(false);
  useEffect(() => {
    const watcher = new ResizeObserver(([entry]) => setRoomy(entry!.contentRect.height >= ROOMY));
    watcher.observe(box.current!);
    return () => watcher.disconnect();
  }, []);
  return [box, roomy] as const;
}

function Held({ position: { quantity, pnl, pnl_pct } }: { position: Position }) {
  return (
    <p className={styles.held}>
      {num(quantity)}주 보유 <Change pct={pnl_pct} amount={pnl} />
    </p>
  );
}
