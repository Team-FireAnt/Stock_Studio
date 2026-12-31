import { useMemo } from 'react';
import type { Order, StockDetail } from '../../api/types';
import { Chart, isMinutes, kindFor, spansDays, StudyMenu, useCandles, useStudies, type ChartKind } from '../../chart';
import { shortDay } from '../../format';
import { FramePicker } from '../../parts/FramePicker';
import { useDayName } from '../../state/day';
import { useIndices } from '../../state/indices';
import { useStatus } from '../../state/status';
import { useStore } from '../../state/store';
import { Button, IconButton, Menu, Panel } from '../../ui';
import styles from './ChartPanel.module.css';
import { KIND_LABEL, look } from './look';

export interface ChartPanelProps {
  stock: StockDetail;
  /** 이 종목에서 체결된 내 주문. 차트에 사고판 자리를 표시한다 */
  orders: Order[];
}

/** 봉 차트와 그 위의 도구 줄 */
export function ChartPanel({ stock, orders }: ChartPanelProps) {
  const { tf, kind, compare } = useStore(look);
  const shown = kindFor(tf, kind);
  const { short } = useDayName();
  const [studies, setStudies] = useStudies('stock');
  const candles = useCandles(stock.symbol, tf, { hours: 'all' });
  const index = useIndices().data?.items.find((i) => i.market === stock.market);
  const days = useStatus()?.days;

  // 시장의 등락률은 그날의 것만, 1분에 하나씩 있다
  const why = isMinutes(tf) ? null : '분봉에서만 비교할 수 있어요';
  const line = compare && !why ? index?.line : undefined;
  const name = index?.name;
  const market = useMemo(() => (line && name ? { name, points: line } : undefined), [line, name]);

  return (
    <Panel flush aria-label="차트" className={styles.panel}>
      <div className={styles.tools}>
        <FramePicker label="차트 단위" value={tf} onChange={(next) => look.set((was) => ({ ...was, tf: next }))} />
        <Menu
          label="차트 모양"
          trigger={(p) => (
            <IconButton
              {...p} size="s" icon={shown === 'candle' ? 'candle' : 'line'} label={`차트 모양: ${KIND_LABEL[shown]}`}
            />
          )}
          items={(Object.keys(KIND_LABEL) as ChartKind[]).map((k) => ({
            label: KIND_LABEL[k], checked: k === shown, onSelect: () => look.set((was) => ({ ...was, kind: k })),
            ...(kindFor(tf, k) === k ? {} : { disabled: true, hint: '틱은 선으로 그려요' }),
          }))}
        />
        <StudyMenu studies={studies} onChange={setStudies} />
        {days?.length === 1 && spansDays(tf) && <p className={styles.only}>{`저장된 ${shortDay(days[0]!)} 하루로 그렸어요`}</p>}
        {index && (
          <span
            className={styles.compare}
            data-tip={why ?? `수집한 종목으로 계산한 ${index.name}의 ${short} 등락률을 함께 그려요`}
          >
            <Button
              size="s" className={styles.toggle} disabled={why !== null}
              aria-label={[`${index.name} 비교`, why].filter(Boolean).join(', ')} aria-pressed={compare && !why}
              onClick={() => look.set((was) => ({ ...was, compare: !was.compare }))}
            >
              {index.name}
              <span className={styles.more}>비교</span>
            </Button>
          </span>
        )}
      </div>
      <div className={styles.chart}>
        <Chart
          symbol={stock.symbol} name={stock.name} tf={tf} kind={kind} tools briefLegend
          bars={candles.bars} prevClose={candles.prevClose} live={candles.live} onNeedOlder={candles.loadOlder}
          studies={studies} orders={orders} compare={market}
          loading={candles.loading} error={candles.error} onRetry={candles.reload}
        />
      </div>
    </Panel>
  );
}
