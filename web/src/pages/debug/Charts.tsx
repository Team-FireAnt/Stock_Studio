import { useMemo, useState } from 'react';
import type { DebugFrame, DebugSession, Order, StrategySymbol } from '../../api/types';
import { Chart, newStudy, useCandles } from '../../chart';
import { kst, kstEpoch, num, pct } from '../../format';
import { timeframeOf } from '../../parts/timeframe';
import { averagePrice } from '../../parts/trades';
import { useHas } from '../../state/status';
import { createSavedStore, useStore } from '../../state/store';
import { dirClass, MARKET, Panel, Segmented, Select, Splitter } from '../../ui';
import type { Drawn } from '../backtests/useDrawings';
import s from './Charts.module.css';
import { frameAt, marketLine } from './frames';

const STUDIES = [newStudy('volume')];
/** 차트가 둘일 때 위의 것이 차지하는 몫(%) */
const HALF = 50;
const LIMITS = [25, 75] as const;
const upper = createSavedStore<number>(
  'stock-studio.debug.upper', HALF, (v): v is number => typeof v === 'number' && v >= LIMITS[0] && v <= LIMITS[1],
);

/** 멈춘 시각 뒤의 봉을 어떻게 둘지 */
export type Later = 'dim' | 'hide';

export interface ChartsProps {
  session: DebugSession;
  frame: DebugFrame;
  drawn: Drawn;
  later: Later;
  onLater: (later: Later) => void;
  /** 봉을 누르면 그 봉이 닫힌 장으로 간다 */
  onGo: (frame: number) => void;
}

/** 조건을 보는 종목과 사고판 종목의 차트. 위아래의 시각이 맞물려 있어 무엇이 먼저였는지 보인다 */
export function Charts({ session, frame, drawn, later, onLater, onGo }: ChartsProps) {
  const { symbols, trade, period_orders: orders } = session;
  const watched = symbols.filter((x) => x.role === 'watch' && x.symbol !== trade.symbol);
  const [picked, setPicked] = useState(watched[0]?.symbol);
  const above = watched.find((x) => x.symbol === picked);
  const below = symbols.find((x) => x.symbol === trade.symbol)!;
  const shared = { session, frame, drawn, later, onGo };
  const share = useStore(upper);
  return (
    <Panel flush aria-label="차트" className={s.panel}>
      <header className={s.head}>
        <State frame={frame} />
        {watched.length > 1 && (
          <Select
            label="조건을 보는 종목" hideLabel size="s" value={picked!} onChange={setPicked}
            options={watched.map((x) => ({ value: x.symbol, label: x.name }))}
          />
        )}
      </header>
      <div className={s.charts}>
        {above && (
          <>
            <OneChart {...shared} stock={above} share={share} />
            <Splitter
              label={`${above.name} 차트 아래쪽 경계`} axis="y" percent value={share} limits={LIMITS}
              onChange={upper.set} onReset={() => upper.set(HALF)}
            />
          </>
        )}
        <OneChart {...shared} stock={below} orders={orders} share={100 - share} />
      </div>
      <footer className={s.foot}>
        <p>봉을 누르면 그때로 가요. {drawn.note}</p>
        <Segmented
          label="멈춘 시각 뒤의 봉" size="s" value={later} onChange={onLater}
          options={[{ value: 'dim', label: '뒤의 봉 흐리게' }, { value: 'hide', label: '감추기' }]}
        />
      </footer>
    </Panel>
  );
}

/** 멈춘 때의 보유와 시장 */
function State({ frame: { position, market_pct } }: { frame: DebugFrame }) {
  const known = useHas('index');
  return (
    <dl className={s.state}>
      <div className={s.held}>
        <dt>보유</dt>
        <dd>
          {position ? (
            <>
              {num(position.quantity)}주{' '}
              <span className={dirClass(position.return_pct)}>{pct(position.return_pct)}</span>
              <small>{averagePrice(position.avg_price)}에 삼</small>
            </>
          ) : '없음'}
        </dd>
      </div>
      {known && (['KOSPI', 'KOSDAQ'] as const).map((market) => {
        const change = market_pct[market];
        return <div key={market}><dt>{MARKET[market]}</dt><dd className={dirClass(change)}>{pct(change)}</dd></div>;
      })}
    </dl>
  );
}

interface OneChartProps extends Omit<ChartsProps, 'onLater'> {
  stock: StrategySymbol;
  orders?: Order[];
  /** 두 차트 가운데 이 차트가 차지하는 몫 */
  share: number;
}

function OneChart({ session, frame, drawn, later, onGo, stock, orders, share }: OneChartProps) {
  const { symbol, name, market } = stock;
  const { frames, interval } = session;
  const tf = interval > 60 ? '5m' : timeframeOf(interval); // 하루에 몇 번만 판단하는 전략이면 그날의 흐름이 보이는 봉을 쓴다
  // 멈춘 날의 봉을 읽는다. 뒤의 봉을 흐리게 보여 주려고 그날의 끝까지 읽되, 기간의 마지막 봉은 넘지 않는다
  const dayEnd = kstEpoch(kst(frame.t).day) + 86_400 - 1;
  const { bars, prevClose, loading, error, reload, loadOlder } = useCandles(symbol, tf, { hours: 'all', at: Math.min(dayEnd, frames.at(-1)!.t) });
  const compare = useMemo(() => {
    const points = marketLine(frames, market, interval);
    return points.length ? { name: MARKET[market], points } : undefined;
  }, [frames, market, interval]);
  return (
    <div className={s.one} style={{ flexGrow: share }}>
      <Chart
        symbol={symbol} name={name} tf={tf} bars={bars} prevClose={prevClose} studies={STUDIES} compact sync="debug"
        compare={compare} orders={orders} drawings={drawn.drawings} cursor={frame.t} hideAfterCursor={later === 'hide'}
        onPick={(start) => onGo(frameAt(frames, start))} onNeedOlder={loadOlder}
        loading={loading} error={error} onRetry={reload}
      />
    </div>
  );
}
