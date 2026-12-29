import { useMemo, useState } from 'react';
import type { BacktestResult, Timeframe, Trade } from '../../api/types';
import { Chart, newStudy, TF_LABEL, useCandles } from '../../chart';
import { hm, kst, mdhm, num, pct } from '../../format';
import { averagePrice, EXIT } from '../../parts/trades';
import { Button, dirClass, Segmented, StockLink } from '../../ui';
import s from './TradeChart.module.css';
import { barClose, frameForDays } from './tradeView';

const STUDIES = [newStudy('volume')];
const FRAMES = (['1m', '5m', '30m'] as const).map((value) => ({ value, label: TF_LABEL[value] }));

export interface TradeChartProps {
  result: BacktestResult;
  trade: Trade;
  /** 봉 길이. 기준 종목 차트와 함께 쓴다 */
  frame: Frame;
  onDebug: (trade: Trade) => void;
}

/** 이 이름의 차트끼리 보는 구간과 십자선을 맞춘다. 종목 차트와 기준 종목 차트가 함께 움직인다 */
const SYNC = 'backtest';

export interface Frame {
  tf: Timeframe;
  pick: (tf: Timeframe) => void;
}
/** 결과 화면의 차트들이 함께 쓰는 봉 길이. 고르기 전에는 기간의 길이에 맞춘다 */
export function useFrame(result: BacktestResult | null): Frame {
  const [picked, setPicked] = useState<Timeframe | null>(null);
  const days = useMemo(() => new Set((result?.equity ?? []).map(([t]) => kst(t).day)).size, [result]);
  return { tf: picked ?? frameForDays(days), pick: setPicked };
}

/** 고른 거래의 종목을 백테스트 기간 전체의 선 차트로 보고, 그 종목을 사고판 때를 모두 찍는다. 처음에는 기간이 한 화면에 들고, 거래를 고르면 그 거래가 가운데에 오게 옮겨 간다 */
export function TradeChart({ result, trade, frame: { tf, pick }, onDebug }: TradeChartProps) {
  const [started, finished] = [result.equity[0]![0], result.equity.at(-1)![0]];
  const end = trade.sell_t ?? finished;
  // 백테스트가 끝난 뒤에 생긴 봉은 그 결과와 상관이 없다
  const candles = useCandles(trade.symbol, tf, { at: barClose(finished, tf) });
  const orders = useMemo(() => result.orders.filter((o) => o.symbol === trade.symbol), [result, trade.symbol]);

  const [bought, sold] = [kst(trade.buy_t), trade.sell_t === null ? null : kst(trade.sell_t)];

  return (
    <div>
      <div className={s.bar}>
        <StockLink stock={trade} mark={24} />
        <p className={s.story}>
          {mdhm(trade.buy_t)} {averagePrice(trade.buy_price)}에 {num(trade.quantity)}주 사서{' '}
          {sold
            ? `${sold.day === bought.day ? hm(end) : mdhm(end)} ${averagePrice(trade.sell_price)}에 ${EXIT[trade.exit]}`
            : '마지막까지 갖고 있었어요'}{' '}
          <b className={dirClass(trade.pnl)}>{pct(trade.pnl_pct)}</b>
        </p>
        <div className={s.tools}>
          <Segmented label="봉 길이" size="s" value={tf} onChange={pick} options={FRAMES} />
          <Button size="s" onClick={() => onDebug(trade)}>디버깅</Button>
        </div>
      </div>
      <div className={s.chart}>
        {/* 종목을 바꾸면 보던 자리를 버리고 기간 전체에서 다시 시작한다 */}
        <Chart
          key={trade.symbol} symbol={trade.symbol} name={trade.name} tf={tf} kind="line" dealDots studies={STUDIES} orders={orders}
          since={started} focus={trade.buy_t} focusEnd={trade.sell_t} bars={candles.bars} prevClose={candles.prevClose} onNeedOlder={candles.loadOlder}
          loading={candles.loading} error={candles.error} onRetry={candles.reload} sync={SYNC} whole
        />
      </div>
    </div>
  );
}

export interface LeaderChartProps {
  result: BacktestResult;
  leader: { symbol: string; name: string };
  /** 아래 차트에서 고른 거래. 같은 때를 가운데로 옮긴다 */
  trade: Trade;
  tf: Timeframe;
}

/** 기준 종목의 주가. 아래의 종목 차트와 보는 구간, 십자선을 함께 쓴다. 전략이 이 종목의 값을 보고 사고팔았으므로 같은 때를 나란히 본다 */
export function LeaderChart({ result, leader, trade, tf }: LeaderChartProps) {
  const [started, finished] = [result.equity[0]![0], result.equity.at(-1)![0]];
  const candles = useCandles(leader.symbol, tf, { at: barClose(finished, tf) });
  return (
    <div>
      <div className={s.bar}>
        <StockLink stock={leader} mark={24} />
        <p className={s.story}>코드의 leader 가 가리키는 회사예요. 아래 차트와 함께 움직여요.</p>
      </div>
      <div className={s.leader}>
        <Chart
          symbol={leader.symbol} name={leader.name} tf={tf} kind="line" dealDots
          since={started} focus={trade.buy_t} focusEnd={trade.sell_t} bars={candles.bars} prevClose={candles.prevClose} onNeedOlder={candles.loadOlder}
          loading={candles.loading} error={candles.error} onRetry={candles.reload} sync={SYNC} whole
        />
      </div>
    </div>
  );
}
