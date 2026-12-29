import { useState } from 'react';
import type { Preview, Timeframe } from '../../api/types';
import { Chart, TF_LABEL, useCandles } from '../../chart';
import { DrawingLegend } from '../../parts/DrawingLegend';
import { useLately } from '../../state/day';
import { pickStock } from '../../state/search';
import { Button, ErrorBox, Skeleton, Tabs } from '../../ui';
import styles from './SharedPreview.module.css';
import { usePreview } from './usePreview';

export interface SharedPreviewProps {
  source: string;
  /** 종목을 정하지 않은 코드를 그려 볼 종목 */
  symbol: string;
  /** 코드가 종목을 정하지 않았을 때만 준다 */
  onSymbol?: (symbol: string) => void;
  onLine: (line: number) => void;
}

/** 공유한 코드가 그리는 것을 최근 이틀의 봉에 겹쳐 본다 */
export function SharedPreview({ source, symbol, onSymbol, onLine }: SharedPreviewProps) {
  const run = usePreview(source, symbol);
  if (!run.preview) {
    if (run.error) return <ErrorBox error={run.error} onRetry={run.again} className={styles.waiting} />;
    return <Skeleton height={420} />;
  }
  if (run.preview.error && !run.preview.symbols.length) return <ErrorBox error={run.preview.error} className={styles.waiting} />;
  return <Drawn preview={run.preview} onSymbol={onSymbol} onLine={onLine} />;
}

const FRAMES: readonly Timeframe[] = ['60m', '30m', '15m', '10m', '5m', '3m', '1m'];
/** 코드가 보는 봉과 같은 차트. 없는 길이면 그보다 짧은 것 가운데 가장 긴 것 */
const frameOf = (minutes: number) => FRAMES.find((tf) => parseInt(tf) <= minutes) ?? '1m';

function Drawn({ preview, onSymbol, onLine }: { preview: Preview } & Pick<SharedPreviewProps, 'onSymbol' | 'onLine'>) {
  const { symbols, drawings } = preview;
  const lately = useLately();
  const [picked, setPicked] = useState<string | null>(null);
  const stock = symbols.find((s) => s.symbol === picked) ?? symbols[0]!;
  const tf = frameOf(drawings.interval);
  const { bars, prevClose, live, loading, error, reload, loadOlder } = useCandles(stock.symbol, tf);

  async function change() {
    const next = await pickStock('차트를 그려 볼 종목');
    if (next) onSymbol?.(next.symbol);
  }
  return (
    <div>
      <div className={styles.head}>
        {symbols.length > 1 ? (
          <Tabs
            label="차트에 띄울 종목" value={stock.symbol} onChange={setPicked} className={styles.tabs}
            tabs={symbols.map((s) => ({ value: s.symbol, label: s.name }))}
          />
        ) : (
          <strong>{stock.name}</strong>
        )}
        <span>{TF_LABEL[tf]}봉 · {lately}</span>
        {onSymbol && <Button size="s" onClick={change}>종목 바꾸기</Button>}
      </div>
      <div className={styles.chart}>
        <Chart
          symbol={stock.symbol} name={stock.name} drawings={drawings} onRetry={reload} onNeedOlder={loadOlder}
          {...{ tf, bars, prevClose, live, loading, error }}
        />
      </div>
      <div className={styles.legend}>
        <DrawingLegend drawings={drawings} symbol={stock.symbol} onLine={onLine} />
      </div>
    </div>
  );
}
