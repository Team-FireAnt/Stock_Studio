import { useEffect, useRef } from 'react';
import type { Preview, StrategySymbol, Timeframe } from '../../api/types';
import { Chart, useCandles } from '../../chart';
import { DrawingLegend } from '../../parts/DrawingLegend';
import { serverNow } from '../../state/clock';
import { pickStock } from '../../state/search';
import { Button, Skeleton, Tabs } from '../../ui';
import styles from './Charts.module.css';
import { useSize } from './layout';
import { rangeAt, roomOf, type Moment } from './moments';
import { SYNC, type ViewRange } from './viewRange';

export interface ChartPaneProps {
  /** 이 자리에서 돌려 볼 종목들 */
  slot: readonly StrategySymbol[];
  symbol: string;
  onSymbol: (symbol: string) => void;
  /** 코드가 종목을 정하지 않았을 때, 차트에 띄울 종목을 바꾼다 */
  onChartSymbol?: (symbol: string) => void;
  tf: Timeframe;
  preview: Preview | null;
  /** 첫 결과를 기다리는 중인지 */
  waiting: boolean;
  /** 종목마다 볼 것이 몇 번 있었는지 */
  counts: ReadonlyMap<string, number>;
  /** 보여 줄 순간 */
  moment: Moment | null;
  range: ViewRange;
  /** 옆으로 좁아서 축과 이름표를 줄인다 */
  slim: boolean;
  onLine: (line: number) => void;
  onHoverLine: (line: number | null) => void;
  activeLine: number | null;
}

/** 줄이지 않은 차트가 차지하는 가장 낮은 높이(px) */
const LOWEST = 200;
const ROLE = { watch: '조건을 보는 종목', trade: '사고파는 종목' } as const;

/** 차트 하나: 어떤 종목인지, 봉과 코드가 그린 것, 그린 것의 이름 */
export function ChartPane({
  slot, symbol, onSymbol, onChartSymbol, tf, preview, waiting, counts, moment, range, slim,
  onLine, onHoverLine, activeLine,
}: ChartPaneProps) {
  const stock = slot.find((s) => s.symbol === symbol) ?? slot[0]!;
  const { bars, prevClose, live, loading, error, reload, loadOlder } = useCandles(stock.symbol, tf, { hours: 'all' });

  const box = useRef<HTMLDivElement>(null);
  const compact = useSize(box).height < LOWEST || slim;

  // 차트는 종목이나 봉의 길이가 바뀌면 마지막 봉으로 간다. 그 뒤에 볼 순간으로 옮긴다
  const oldest = bars[0]?.[0];
  const covered = !moment || oldest === undefined || oldest <= moment.t;
  useEffect(() => {
    if (oldest === undefined) return;
    const pick = moment && ((width: number) => rangeAt(moment.t, tf, serverNow(), roomOf(width)));
    if (covered) range.show(pick, box.current!.clientWidth);
    else loadOlder(); // 읽고 나면 다시 온다
  }, [moment, tf, stock.symbol, oldest === undefined, covered, range]);

  // 차트의 크기가 정해지거나 바뀌면 보던 구간을 그 크기에 다시 맞춘다. 차트가 제 크기를 먼저 알아야 한다
  useEffect(() => {
    const sized = new ResizeObserver(() => box.current && range.fit(box.current.clientWidth)); // 화면을 떠난 뒤에도 한 번 온다
    sized.observe(box.current!);
    return () => sized.disconnect();
  }, [range]);

  async function change() {
    const next = await pickStock('차트에 띄울 종목');
    if (next) onChartSymbol?.(next.symbol);
  }
  const role = onChartSymbol ? '차트에 띄운 종목' : ROLE[stock.role];
  return (
    <section className={styles.pane} aria-label={`${role} ${stock.name}`}>
      <header className={styles.paneHead}>
        <h3 className={styles.role}>{role}</h3>
        {onChartSymbol && <Button size="s" kind="quiet" onClick={change}>종목 바꾸기</Button>}
        {slot.length > 1 && (
          <Tabs
            label={`${role} 고르기`} className={styles.stocks} value={stock.symbol} onChange={onSymbol}
            tabs={slot.map((s) => ({ value: s.symbol, label: s.name, count: counts.get(s.symbol) }))}
          />
        )}
      </header>
      <div ref={box} className={styles.chart}>
        <Chart
          symbol={stock.symbol} name={stock.name} {...{ tf, bars, prevClose, live, loading, error, compact }}
          drawings={preview?.drawings} orders={preview?.orders} dealDots sync={SYNC} onRetry={reload} onNeedOlder={loadOlder}
        />
      </div>
      <div className={styles.legend} data-empty={(!preview && !waiting) || undefined}>
        {preview ? (
          <DrawingLegend
            drawings={preview.drawings} orders={preview.orders} symbol={stock.symbol}
            onLine={onLine} onHoverLine={onHoverLine} activeLine={activeLine}
          />
        ) : (
          waiting && <Skeleton width={180} height={16} />
        )}
      </div>
    </section>
  );
}
