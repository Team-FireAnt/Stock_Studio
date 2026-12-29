import { useMemo, useState } from 'react';
import type { BacktestResult, Timeframe, Trade } from '../../api/types';
import { Chart, newStudy, TF_LABEL, useCandles } from '../../chart';
import { hm, kst, mdhm, num, pct } from '../../format';
import { averagePrice, EXIT } from '../../parts/trades';
import { Button, dirClass, IconButton, Segmented, StockLink } from '../../ui';
import s from './TradeChart.module.css';
import { barClose, frameForDays } from './tradeView';

const STUDIES = [newStudy('volume')];
const FRAMES = (['1m', '5m', '30m'] as const).map((value) => ({ value, label: TF_LABEL[value] }));

export interface TradeChartProps {
  result: BacktestResult;
  trade: Trade;
  /** 앞뒤로 넘길 거래들 */
  trades: readonly Trade[];
  onSelect: (trade: Trade) => void;
  onDebug: (trade: Trade) => void;
}

/** 고른 거래의 종목을 백테스트 기간 전체의 선 차트로 보고, 그 종목을 사고판 때를 모두 찍는다. 처음에는 기간이 한 화면에 들고, 거래를 고르면 그 거래가 가운데에 오게 옮겨 간다 */
export function TradeChart({ result, trade, trades, onSelect, onDebug }: TradeChartProps) {
  const [picked, setPicked] = useState<Timeframe | null>(null);
  const [started, finished] = [result.equity[0]![0], result.equity.at(-1)![0]];
  const end = trade.sell_t ?? finished;
  const days = useMemo(() => new Set(result.equity.map(([t]) => kst(t).day)).size, [result]);
  const tf = picked ?? frameForDays(days);
  // 백테스트가 끝난 뒤에 생긴 봉은 그 결과와 상관이 없다
  const candles = useCandles(trade.symbol, tf, { at: barClose(finished, tf) });
  const orders = useMemo(() => result.orders.filter((o) => o.symbol === trade.symbol), [result, trade.symbol]);

  const [bought, sold] = [kst(trade.buy_t), trade.sell_t === null ? null : kst(trade.sell_t)];
  const place = trades.findIndex((t) => t.no === trade.no);
  const move = (to: number) => ({ disabled: !trades[to], onClick: () => onSelect(trades[to]!) });

  return (
    <div>
      <div className={s.bar}>
        <div className={s.pick}>
          <IconButton size="s" icon="chevron-left" label="앞 거래" {...move(place - 1)} />
          <b>{trade.no}번</b>
          <IconButton size="s" icon="chevron-right" label="다음 거래" {...move(place + 1)} />
        </div>
        <StockLink stock={trade} mark={24} />
        <p className={s.story}>
          {mdhm(trade.buy_t)} {averagePrice(trade.buy_price)}에 {num(trade.quantity)}주 사서{' '}
          {sold
            ? `${sold.day === bought.day ? hm(end) : mdhm(end)} ${averagePrice(trade.sell_price)}에 ${EXIT[trade.exit]}`
            : '마지막까지 갖고 있었어요'}{' '}
          <b className={dirClass(trade.pnl)}>{pct(trade.pnl_pct)}</b>
        </p>
        <div className={s.tools}>
          <Segmented label="봉 길이" size="s" value={tf} onChange={setPicked} options={FRAMES} />
          <Button size="s" onClick={() => onDebug(trade)}>디버깅</Button>
        </div>
      </div>
      <div className={s.chart}>
        {/* 종목을 바꾸면 보던 자리를 버리고 기간 전체에서 다시 시작한다 */}
        <Chart
          key={trade.symbol} symbol={trade.symbol} name={trade.name} tf={tf} kind="line" studies={STUDIES} orders={orders}
          since={started} focus={trade.buy_t} focusEnd={trade.sell_t} bars={candles.bars} prevClose={candles.prevClose} onNeedOlder={candles.loadOlder}
          loading={candles.loading} error={candles.error} onRetry={candles.reload}
        />
      </div>
    </div>
  );
}
