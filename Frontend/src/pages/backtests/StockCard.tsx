import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import type { ChartEngine } from "@/chart/engine";
import { MarketChart } from "@/chart/MarketChart";
import type { TradeDot } from "@/chart/model";
import type { ChartSettings } from "@/chart/settings";
import { StockName } from "@/components/stock";
import { Empty, Segmented } from "@/components/ui";
import { at, momentLabel } from "@/lib/clock";
import { number, percent, plainPercent, toneOf, won } from "@/lib/format";
import { rangeFeed } from "@/lib/feed";
import { byName, nameOf, useStocks } from "@/lib/stocks";
import { createSavedStore, useStore } from "@/lib/store";
import type { BacktestResult, Interval, Trade } from "@/lib/types";
import { EXIT_LABEL, StrategyOrderTable, TradeTable } from "@/strategy/results";
import { INDICATORS, type Indicator } from "@/vm/indicators";
import { atFillOpen, dotsOf, fillsOf, tradeOfDot } from "./curve";
import { DotMenu, FillTip, type DotSpot } from "./DotMenu";

// 종목별 차트와 거래(FE-BT-12~16). 차트와 목록은 늘 같은 종목을 보여 준다.

const VOLUME: Indicator[] = [{ id: "volume", kind: "volume", length: INDICATORS.volume.length ?? 20, color: "orange", on: true }];
const NO_VOLUME: Indicator[] = [];
const LINE: ChartSettings = { kind: "line", extended: true, legend: true, indicators: VOLUME, compare: null };
const NO_OVERLAYS: [] = [];
const GROUP = "backtest";
/** 처음에 기간 전체가 보이게 한다. 봉은 한꺼번에 받으므로 다 받은 뒤에 한 번만 맞춘다. */
const WHOLE = Number.MAX_SAFE_INTEGER;
const BAR_LENGTHS: { value: Interval; label: string }[] = [{ value: "1m", label: "1분" }, { value: "5m", label: "5분" }, { value: "30m", label: "30분" }];
const barLength = createSavedStore<Interval | null>("backtest:interval", null);

/** 백테스트한 기간의 봉. 장 시작 전과 마감 뒤의 봉까지 읽는다. */
export const periodOf = (from: string, to: string): [number, number] => [at(from, 8), at(to, 20)];

export function StockCards({ id, result, from, to, picked, onPick }: {
  id: number; result: BacktestResult; from: string; to: string; picked: Trade; onPick: (no: number) => void;
}) {
  const navigate = useNavigate();
  const chosen = useStore(barLength);
  const interval = chosen ?? (result.summary.days <= 3 ? "5m" : "30m");
  const [start, end] = periodOf(from, to);
  const { leader } = result;
  const code = picked.code;
  const trades = useMemo(() => result.trades.filter((trade) => trade.code === code), [result.trades, code]);
  const fills = useMemo(() => fillsOf(result.orders), [result.orders]);
  const traded = useMemo(() => {
    const counts = new Map<string, number>(); // 산 것과 판 것을 따로 센다. 더하면 요약의 거래 횟수다
    for (const fill of fills) counts.set(fill.code, (counts.get(fill.code) ?? 0) + 1);
    return byName([...counts.keys()]).map((item) => [item, counts.get(item)!] as const);
  }, [fills]);
  const mine = useMemo(() => fills.filter((fill) => fill.code === code), [fills, code]);
  const dots = useMemo(() => atFillOpen(dotsOf(mine, trades, picked.no, false, nameOf)), [mine, trades, picked.no]);
  const feed = useMemo(() => rangeFeed(code, interval, start, end), [code, interval, start, end]);
  const [engine, setEngine] = useState<ChartEngine | null>(null);
  const [spot, setSpot] = useState<DotSpot | null>(null);
  useEffect(() => engine?.reveal(picked.buy_t), [engine, picked]);
  const click = (hit: TradeDot[], x: number, y: number) => (hit.length === 1 ? onPick(tradeOfDot(hit[0].id)) : setSpot({ dots: hit, x, y }));
  const debug = (trade: Trade) => void navigate(`/backtests/${id}/debug/${trade.no}`);
  return (
    <>
      {leader && <LeaderCard code={leader} interval={interval} start={start} end={end} />}
      <section className="card stock-card" aria-label="종목별 차트와 거래">
        <div className="card-head">
          <h2>종목별 차트와 거래 <small className="muted">백테스트 기간의 주가와 그 종목을 사고판 때</small></h2>
          {traded.length > 1 && (
            <select className="select" aria-label="볼 종목" value={code} onChange={(event) => onPick(result.trades.find((trade) => trade.code === event.target.value)!.no)}>
              {traded.map(([item, count]) => <option key={item} value={item}>{nameOf(item)} {count}번</option>)}
            </select>
          )}
        </div>
        <div className="picked-trade">
          <StockName code={code} name={nameOf(code)} size={24} />
          <span className="soft">{tradeSentence(picked)} <b className={toneOf(picked.pnl_pct)}>{percent(picked.pnl_pct)}</b></span>
          <span className="row picked-tools">
            <Segmented label="봉 길이" value={interval} onChange={(next) => barLength.set(next)} options={BAR_LENGTHS} />
            <button type="button" className="button small" onClick={() => debug(picked)}>디버깅</button>
          </span>
        </div>
        <div className="period-chart traded">
          <MarketChart
            code={code} interval={interval} settings={LINE} feed={feed} overlays={NO_OVERLAYS} dots={dots} group={GROUP} bounded initialCount={WHOLE} engineRef={setEngine} onDotClick={click}
            legendExtra={(scene) => (
              <>
                {!spot && <FillTip scene={scene} fills={mine} />}
                {spot && <DotMenu spot={spot} fills={mine} onClose={() => setSpot(null)} onPick={(dot) => onPick(tradeOfDot(dot.id))} />}
              </>
            )}
          />
        </div>
        <TradeTable trades={trades} picked={picked.no} onPick={(trade) => onPick(trade.no)} showStock={false} action={(trade) => <button type="button" className="button small" onClick={(event) => { event.stopPropagation(); debug(trade); }}>디버깅</button>} />
      </section>
    </>
  );
}

function LeaderCard({ code, interval, start, end }: { code: string; interval: Interval; start: number; end: number }) {
  const feed = useMemo(() => rangeFeed(code, interval, start, end), [code, interval, start, end]);
  return (
    <section className="card stock-card" aria-label="기준 종목 차트">
      <div className="card-head"><h2>기준 종목 차트 <small className="muted">전략이 값을 본 종목의 주가</small></h2></div>
      <div className="picked-trade"><StockName code={code} name={nameOf(code)} size={24} /><span className="soft">코드의 leader가 가리키는 회사예요. 아래 차트와 함께 움직여요.</span></div>
      <div className="period-chart"><MarketChart code={code} interval={interval} settings={LINE} indicators={NO_VOLUME} feed={feed} overlays={NO_OVERLAYS} group={GROUP} bounded initialCount={WHOLE} /></div>
    </section>
  );
}

export function tradeSentence(trade: Trade): string {
  const buy = `${momentLabel(trade.buy_t)} ${won(trade.buy_price)}에 ${number(trade.shares)}주 사서`;
  if (trade.sell_t === null || trade.sell_price === null) return `${buy} 끝까지 들고 있었어요`;
  return `${buy} ${momentLabel(trade.sell_t)} ${won(trade.sell_price)}에 ${trade.exit === "stop_loss" ? "손절" : trade.exit === "sell" ? "팔았어요" : EXIT_LABEL[trade.exit]}`;
}

/** 거래가 없을 때. 내려던 주문이나, 조건별로 맞은 횟수를 보여 준다(FE-BT-17). */
export function NoTradeCard({ result }: { result: BacktestResult }) {
  useStocks(result.symbols.map((symbol) => symbol.code));
  const hits = result.condition_hits;
  if (result.orders.length > 0) {
    return (
      <section className="card card-pad"><h2>체결된 거래가 없어요</h2><p className="muted">조건이 맞아 주문은 냈지만 체결되지 않았어요. 까닭은 아래에 있어요.</p><StrategyOrderTable orders={result.orders} /></section>
    );
  }
  if (!hits) return <section className="card"><Empty title="거래가 없어요">이 기간에는 사는 조건이 모두 맞은 때가 없었어요.</Empty></section>;
  return (
    <section className="card card-pad">
      <h2>거래가 없어요</h2>
      <p className="muted">이 기간에는 사는 조건이 한꺼번에 맞은 때가 없었어요. 조건마다 맞은 횟수를 보고 어느 조건이 까다로운지 살펴보세요. 봉 {number(hits.bars)}개를 봤어요.</p>
      <ul className="hit-list">
        {hits.conditions.map((condition, index) => (
          <li key={index}>
            <code>{condition.text}</code>
            <span className="hit-bar"><i style={{ width: `${hits.bars ? (condition.hits / hits.bars) * 100 : 0}%` }} /></span>
            <span className="num">{number(condition.hits)}번 <small className="muted">{plainPercent(hits.bars ? (condition.hits / hits.bars) * 100 : 0)}</small></span>
          </li>
        ))}
      </ul>
    </section>
  );
}
