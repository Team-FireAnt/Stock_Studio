import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { Link } from "@/components/link";
import type { ChartEngine } from "@/chart/engine";
import { MarketChart } from "@/chart/MarketChart";
import type { TradeDot } from "@/chart/model";
import { DEFAULT_CHART, type ChartSettings } from "@/chart/settings";
import { useFeed } from "@/chart/useRun";
import { Icon } from "@/components/Icon";
import { PanelEditor, PanelGrid, usePanelLayout, type PanelInfo, type PanelWidth, type SavedLayouts } from "@/components/PanelGrid";
import { shiftSizes, type PanelLayout } from "@/components/panelLayout";
import { Empty, Problem, ResizeHandle, Segmented, Skeleton, useSize } from "@/components/ui";
import { at as timeAt, dayLabel, dayOf, dayStart, shortDay } from "@/lib/clock";
import { rangeFeed, type RangeFeed } from "@/lib/feed";
import { number, percent, toneOf, won } from "@/lib/format";
import { nameOf, useStocks } from "@/lib/stocks";
import { createSavedStore, useStore } from "@/lib/store";
import type { Backtest, BacktestResult, Interval, Trade } from "@/lib/types";
import { dotsOf, fillsOf } from "@/pages/backtests/curve";
import { useBacktest } from "@/pages/backtests/useBacktest";
import { useStrategies } from "@/strategy/live";
import { useCheckState } from "@/strategy/useCheck";
import { INDICATORS, type Indicator } from "@/vm/indicators";
import { Controls, playSpeed, Steps, type Walk } from "./Controls";
import { BookThen, ConditionPanel, FactPanel, RecentBars } from "./Panels";
import { eventsOf, holdingAt, judgedConditions, marketThen, momentsOf, nextEvent, stopLossOf, type Holding, type MarketThen } from "./replay";
import { useJudge, useReplayFeeds } from "./sources";
import "@/strategy/strategy.css";
import "@/pages/stock/stock.css";
import "./debugger.css";

export default function DebuggerPage() {
  const params = useParams();
  const id = Number(params.id) || null;
  const { backtest, error, reload } = useBacktest(id);
  const back = <Link to={`/backtests/${id ?? ""}`} className="button small">결과로 돌아가기</Link>;
  if (!backtest) {
    return <div className="page"><section className="card card-pad">{error ? <Problem error={error} onRetry={() => void reload()} title="백테스트를 열지 못했어요" /> : <Skeleton rows={9} height={40} />}</section></div>;
  }
  const { result } = backtest;
  if (!result) return <div className="page"><section className="card"><Empty title="아직 결과가 없는 백테스트예요" action={back}>백테스트가 끝나면 거래를 하나씩 되짚어 볼 수 있어요.</Empty></section></div>;
  const trade = result.trades.find((item) => item.no === Number(params.no));
  if (!trade) return <div className="page"><section className="card"><Empty title={`${params.no}번 거래가 없어요`} action={back}>이 백테스트의 거래는 {number(result.trades.length)}개예요.</Empty></section></div>;
  return <Replay key={`${backtest.id}:${trade.code}`} backtest={backtest} result={result} trade={trade} />;
}

// ------------------------------------------------------------------ 되짚기

const PANEL_IDS = ["chart", "conditions", "book", "recent", "facts"] as const;
type PanelId = (typeof PANEL_IDS)[number];
const column = (size: number, ...ids: PanelId[]) => ({ size, panels: ids.map((id) => ({ id, size: 1 })) });
const DEFAULTS: Record<PanelWidth, PanelLayout<PanelId>> = {
  wide: [
    { height: 640, columns: [column(68, "chart"), column(32, "conditions")] },
    { height: 400, columns: [column(34, "book"), column(66, "recent")] },
    { height: 640, columns: [column(1, "facts")] },
  ],
  middle: [
    { height: 600, columns: [column(62, "chart"), column(38, "conditions")] },
    { height: 390, columns: [column(42, "book"), column(58, "recent")] },
    { height: 640, columns: [column(1, "facts")] },
  ],
  narrow: [
    { height: 560, columns: [column(1, "chart")] },
    { height: 400, columns: [column(1, "conditions"), column(1, "book")] },
    { height: 320, columns: [column(1, "recent")] },
    { height: 640, columns: [column(1, "facts")] },
  ],
};
const savedLayouts = createSavedStore<SavedLayouts<PanelId>>("debug:layout", {});
const NOWHERE = -1;

function Replay({ backtest, result, trade }: { backtest: Backtest; result: BacktestResult; trade: Trade }) {
  const { request } = backtest;
  const { code } = trade;
  const { leader, interval } = result;
  const { strategies } = useStrategies();
  const strategy = strategies.find((item) => item.id === request.strategy_id) ?? null;
  useStocks(useMemo(() => [code, ...(leader ? [leader] : [])], [code, leader]));
  const { check, problem: checkProblem } = useCheckState(request.source);
  const isLeader = leader === code; // 기준 종목 자신을 사고판 거래. 봉은 하나만 읽고 차트도 하나만 둔다
  const { feed, leaderFeed } = useReplayFeeds(code, isLeader ? null : leader, interval, request.from, request.to, check);
  const version = `${useFeed(feed)}|${useFeed(leaderFeed)}`;

  const bars = feed?.bars;
  const first = bars ? bars.lowerBound(dayStart(request.from) + 1) : 0; // 앞쪽의 지표용 봉은 넘기지 않는다
  const last = (bars?.length ?? 0) - 1;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const events = useMemo(() => (bars && last >= 0 ? eventsOf(result.orders, code, bars) : []), [result.orders, code, bars, last, version]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const moments = useMemo(() => (bars && last >= 0 ? momentsOf(result, trade, bars) : null), [result, trade, bars, last, version]);

  const walk = useWalk(trade, feed, first, last, moments ? moments.before ?? moments.buy : NOWHERE);
  const holding = walk ? holdingAt(events, walk.at) : null;
  const judged = useJudge({ source: request.source, check, feed, leaderFeed: isLeader ? feed : leaderFeed, leader, version, index: walk?.at ?? NOWHERE, holding, playing: walk?.playing ?? false });

  const indexes = useIndexes(interval, request.from, request.to);
  const [box, size] = useSize<HTMLDivElement>();
  const width: PanelWidth = size.width >= 1000 ? "wide" : size.width >= 820 ? "middle" : "narrow";
  const { layout, save } = usePanelLayout(savedLayouts, width, DEFAULTS, PANEL_IDS);
  const [editing, setEditing] = useState(false);
  const navigate = useNavigate();
  const place = result.trades.indexOf(trade);
  const beside = (step: number) => result.trades[place + step];
  const open = (next: Trade | undefined) => next && void navigate(`/backtests/${backtest.id}/debug/${next.no}`, { replace: true });

  const market = walk ? marketThen(indexes.map(({ name, feed: { bars } }) => ({ name, bars })), walk.t) : [];
  const panels: Record<PanelId, PanelInfo> | null = !walk || !feed || !bars ? null : {
    chart: { title: "차트", least: 420, render: () => <Charts backtest={backtest} result={result} trade={trade} feed={feed} leaderFeed={leaderFeed} walk={walk} holding={holding} market={market} /> },
    conditions: {
      title: "조건별 결과", least: 300, render: () => {
        const ordered = events.filter((event) => event.at === walk.at && event.kind === "ordered").map((event) => event.order);
        const fresh = judged?.at === walk.at || walk.playing;
        const problem = checkProblem ? `조건을 다시 계산할 수 없어요. ${checkProblem}` : check && !check.ok ? "그때의 코드를 지금의 언어로 읽지 못해서 조건을 다시 계산할 수 없어요. 주문을 낸 봉의 값은 저장돼 있어요." : judged?.problem ?? null;
        return (
          <ConditionPanel
            conditions={judgedConditions(fresh ? judged?.evaluated?.conditions ?? null : null, check?.ok ? check.cards : [], ordered, request.source)} problem={problem} events={events} walk={walk}
            stopLoss={check?.ok ? stopLossOf(check.cards) : null} returned={holding ? ((bars.close[walk.at] - holding.average) / holding.average) * 100 : null}
          />
        );
      },
    },
    book: { title: "그때의 호가", least: 380, render: () => <BookThen code={code} walk={walk} feed={feed} /> },
    recent: { title: "직전 시세", least: 260, render: () => <RecentBars walk={walk} feed={feed} /> },
    facts: { title: "그때의 사실", least: 260, render: () => <FactPanel backtest={backtest} result={result} trade={trade} check={check} unchecked={checkProblem !== null} walk={walk} events={events} market={market} strategy={strategy} /> },
  };

  return (
    <div className="debugger-page">
      <header className="card debug-head">
        <Link to={`/backtests/${backtest.id}?trade=${trade.no}`} className="text-button"><Icon name="left" size={18} /> 결과</Link>
        <div className="debug-title"><h1>{trade.no}번 거래, {nameOf(code)} {number(trade.shares)}주</h1><p className="muted ellipsis">{backtest.name}{walk && ` · ${dayLabel(dayOf(walk.t - 1))}`}</p></div>
        <button type="button" className="icon-button" aria-label="앞의 거래" title="앞의 거래" disabled={!beside(-1)} onClick={() => open(beside(-1))}><Icon name="left" size={18} /></button>
        <button type="button" className="icon-button" aria-label="뒤의 거래" title="뒤의 거래" disabled={!beside(1)} onClick={() => open(beside(1))}><Icon name="right" size={18} /></button>
        <span className="grow" />
        <button type="button" className="button small edit-panels" aria-pressed={editing} onClick={() => setEditing((now) => !now)}><Icon name="layout" size={16} /> {editing ? "편집 끝내기" : "패널 편집"}</button>
        {strategy && <Link to={`/strategies/${strategy.id}`} className="button small">전략 고치러 가기</Link>}
      </header>
      {walk && moments ? (
        <>
          <Controls walk={walk} events={events} next={nextEvent(events, walk.at)} />
          <Steps walk={walk} moments={moments} trade={trade} />
        </>
      ) : feed?.status === "error" ? <section className="card"><Problem error={feed.error} onRetry={() => void feed.reload()} title="그때의 봉을 읽지 못했어요" /></section>
        : feed?.status === "ready" && last < first ? <section className="card"><Empty title="그때의 봉이 없어요">저장된 시세가 지워졌거나 아직 준비되지 않은 기간이에요.</Empty></section>
          : <section className="card card-pad"><Skeleton rows={6} height={48} /></section>}
      <div ref={box} className="stock-panels">
        {panels && editing && <PanelEditor layout={layout} onLayout={save} panels={panels} onDone={() => setEditing(false)} />}
        {panels && size.width > 0 && <PanelGrid layout={layout} onLayout={save} panels={panels} editing={editing} height={0} />}
      </div>
    </div>
  );
}

/** 멈춘 봉과 재생. 멈춘 때는 주소에 남긴다(FE-DBG-03). 봉을 더 읽어 자리가 밀려도 어긋나지 않게 시각으로 기억한다. */
function useWalk(trade: Trade, feed: RangeFeed | null, first: number, last: number, start: number): Walk | null {
  const [search, setSearch] = useSearchParams();
  const [stop, setStop] = useState<{ no: number; t: number } | null>(null);
  const [playing, setPlaying] = useState(false);
  const speed = useStore(playSpeed);
  const bars = feed?.bars;
  const ready = bars !== undefined && last >= first && start >= 0;
  const kept = Number(search.get("at")) || null;
  const t = stop?.no === trade.no ? stop.t : kept;
  const at = !ready ? NOWHERE : Math.min(last, Math.max(first, t === null ? start : bars.lowerBound(t + 1) - 1));

  const latest = useRef({ at, last });
  latest.current = { at, last };
  const go = useCallback((next: number) => {
    if (!bars) return;
    latest.current.at = next;
    setStop({ no: trade.no, t: bars.t[next] });
  }, [bars, trade.no]);

  useEffect(() => setPlaying(false), [trade.no]);
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => {
      const { at: now, last: end } = latest.current;
      if (now >= end) setPlaying(false);
      else go(now + 1);
    }, 1000 / speed);
    return () => clearInterval(timer);
  }, [playing, speed, go]);

  // 넘기는 동안 주소를 계속 바꾸면 브라우저가 막는다. 멈춘 뒤에 한 번만 적는다.
  const stopped = stop?.no === trade.no && !playing ? stop.t : null;
  useEffect(() => {
    if (stopped === null) return;
    const timer = setTimeout(() => setSearch({ at: String(stopped) }, { replace: true, preventScrollReset: true }), 300);
    return () => clearTimeout(timer);
  }, [stopped, setSearch]);

  return ready ? { first, last, at, t: bars.t[at], playing, go, play: setPlaying } : null;
}

function useIndexes(interval: Interval, from: string, to: string): { name: string; feed: RangeFeed }[] {
  const feeds = useMemo(() => [
    { name: "코스피", feed: rangeFeed("KOSPI", interval, timeAt(from, 8), timeAt(to, 20)) }, { name: "코스닥", feed: rangeFeed("KOSDAQ", interval, timeAt(from, 8), timeAt(to, 20)) },
  ], [interval, from, to]);
  useFeed(feeds[0].feed);
  useFeed(feeds[1].feed);
  return feeds;
}

// ------------------------------------------------------------------ 차트

const VOLUME: Indicator[] = [{ id: "volume", kind: "volume", length: INDICATORS.volume.length ?? 20, color: "orange", on: true }];
const CANDLES: ChartSettings = { ...DEFAULT_CHART, kind: "candle", extended: true, legend: true, indicators: VOLUME, compare: null };
const NO_OVERLAYS: [] = [];
const GROUP = "debugger";
const afterMode = createSavedStore<"dim" | "hide">("debug:after", "dim");
const chartShare = createSavedStore("debug:chart-share", 0.5);

function Charts({ backtest, result, trade, feed, leaderFeed, walk, holding, market }: {
  backtest: Backtest; result: BacktestResult; trade: Trade; feed: RangeFeed; leaderFeed: RangeFeed | null; walk: Walk; holding: Holding | null; market: MarketThen[];
}) {
  const after = useStore(afterMode);
  const share = useStore(chartShare);
  const { t, first, last, go } = walk;
  const [engine, setEngine] = useState<ChartEngine | null>(null);
  const [leaderEngine, setLeaderEngine] = useState<ChartEngine | null>(null);
  const [area, size] = useSize<HTMLDivElement>();
  // 멈춘 때까지의 체결만 찍는다(FE-DBG-06).
  const dots = useMemo(() => dotsOf(fillsOf(result.orders).filter((fill) => fill.code === trade.code && fill.filled_t <= t), result.trades, trade.no, false, nameOf), [result, trade, t]);
  const layer = useMemo(() => ({ name: backtest.name, source: backtest.request.source, preview: true }), [backtest]);
  const cursor = useMemo(() => ({ t, after }), [t, after]);
  const lead = leaderFeed?.bars;
  const leadIndex = lead ? lead.lowerBound(t + 1) - 1 : -1;
  const leadT = lead && leadIndex >= 0 ? lead.t[leadIndex] : null;
  useEffect(() => {
    engine?.reveal(t);
    if (leadT !== null) leaderEngine?.reveal(leadT);
  }, [engine, leaderEngine, t, leadT]);
  const leaderCursor = useMemo(() => ({ t: leadT ?? 0, after }), [leadT, after]);
  const readLeader = useCallback((code: string) => leaderFeed ?? (code === feed.code ? feed : null), [leaderFeed, feed]);
  const jump = (when: number) => go(Math.min(last, Math.max(first, feed.bars.lowerBound(when))));
  const openDot = (hit: TradeDot[]) => jump(hit.at(-1)!.t);
  const price = feed.bars.close[walk.at];
  const returned = holding ? ((price - holding.average) / holding.average) * 100 : null;
  return (
    <div className="debug-charts">
      <div className="debug-holding">
        <span className="muted">보유</span>
        {holding ? <><b>{number(holding.shares)}주</b> <b className={toneOf(returned)}>{percent(returned)}</b> <span className="muted">{won(Math.round(holding.average))}에 삼</span></> : <b>없음</b>}
        <span className="grow" />
        {market[0]?.closedDay && <span className="debug-market muted">{shortDay(market[0].closedDay)} 마감</span>}
        {market.map((item) => <span key={item.name} className="debug-market"><span className="muted">{item.name}</span> <b className={toneOf(item.change)}>{percent(item.change)}</b></span>)}
      </div>
      <div ref={area} className="debug-chart-area">
        {leaderFeed && (
          <>
            <div style={{ flexGrow: share }}><MarketChart code={leaderFeed.code} interval={leaderFeed.interval} settings={CANDLES} feed={leaderFeed} overlays={NO_OVERLAYS} group={GROUP} cursor={leaderCursor} initialCount={140} engineRef={setLeaderEngine} onBarClick={jump} /></div>
            <ResizeHandle direction="column" label="두 차트의 높이 바꾸기" onDrag={(delta) => chartShare.set((now) => shiftSizes([now, 1 - now], 0, delta, Math.max(1, size.height), 120)[0])} />
          </>
        )}
        <div style={{ flexGrow: leaderFeed ? 1 - share : 1 }}>
          <MarketChart
            code={trade.code} interval={result.interval} settings={CANDLES} feed={feed} leaderFeed={readLeader} strategy={layer} overlays={NO_OVERLAYS} dots={dots} group={GROUP} cursor={cursor} initialCount={140}
            engineRef={setEngine} onBarClick={jump} onDotClick={openDot}
          />
        </div>
      </div>
      <div className="debug-chart-foot"><span className="muted">봉을 누르면 그때로 가요.</span><span className="grow" /><Segmented label="멈춘 때보다 뒤의 봉" value={after} onChange={(next) => afterMode.set(next)} options={[{ value: "dim", label: "뒤의 봉 흐리게" }, { value: "hide", label: "감추기" }]} /></div>
    </div>
  );
}
