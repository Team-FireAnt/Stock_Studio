import { useMemo } from "react";
import { OutLink } from "@/components/link";
import { CodeView } from "@/alchemy/CodePane";
import { Icon } from "@/components/Icon";
import { classes, Empty, InfoTip, Tabs } from "@/components/ui";
import { PastGraph } from "@/graph/PastGraph";
import { api } from "@/lib/api";
import { addDays, at as timeAt, dayOf, dayStart, momentLabel, shortDay, timeLabel } from "@/lib/clock";
import { number, percent, plainPercent, toneOf, withUnit } from "@/lib/format";
import type { RangeFeed } from "@/lib/feed";
import { useQuery } from "@/lib/query";
import { nameOf } from "@/lib/stocks";
import { createSavedStore, useStore } from "@/lib/store";
import type { Backtest, BacktestResult, CheckResult, Orderbook, Strategy, Trade } from "@/lib/types";
import { useRestoreCode } from "@/pages/backtests/CodeDialog";
import { OrderbookTable } from "@/stock/Orderbook";
import { EVENT_LABEL, EventNotes, eventNotes, joinEvents, readAllEvents } from "@/stock/together";
import { StrategyOrderTable } from "@/strategy/results";
import type { Walk } from "./Controls";
import { ordersKnownAt, sentenceOf, slippageOf, type JudgedCondition, type MarketThen, type OrderEvent } from "./replay";
import { useLatest } from "./sources";

const EMPTY_VALUE = "모름";

// ------------------------------------------------------------------ 조건별 결과

export function ConditionPanel({ conditions, problem, events, walk, stopLoss, returned }: {
  conditions: JudgedCondition[]; problem: string | null; events: OrderEvent[]; walk: Walk;
  stopLoss: number | null;
  /** 보유 수익률(%). 가진 것이 없으면 null이다. */
  returned: number | null;
}) {
  const on = conditions.filter((condition) => condition.passed).length;
  const now = events.filter((event) => event.at === walk.at);
  const groups = [
    { title: "사는 조건", items: conditions.filter((condition) => condition.side === "buy") },
    { title: "파는 조건", items: conditions.filter((condition) => condition.side === "sell") },
    { title: null, items: conditions.filter((condition) => condition.side === null) },
  ].filter((group) => group.items.length > 0);
  return (
    <div className="debug-panel">
      <h2>조건별 결과 {conditions.length > 0 && <small className="muted">{conditions.length}개 가운데 {on}개 켜짐</small>}</h2>
      <div className="debug-scroll">
        {conditions.length === 0 && (problem ? <Empty title="조건을 계산하지 못했어요">{problem}</Empty> : <div className="graph-wait"><span className="spinner" /></div>)}
        {groups.map((group, index) => (
          <section key={index} className="debug-group">
            {groups.length > 1 && group.title && <h3>{group.title}</h3>}
            <ul>{group.items.map((condition, order) => <Judged key={order} condition={condition} />)}</ul>
          </section>
        ))}
        {stopLoss !== null && returned !== null && (
          <section className="debug-group">
            <h3>손절 <InfoTip>손절은 전략의 조건이 아니라 늘 켜져 있는 안전장치예요. 봉이 끝날 때 보유 수익률이 기준보다 낮으면 다음 봉에서 팔아요.</InfoTip></h3>
            <p className="debug-stop"><span className="muted">보유 수익률</span> <b className={toneOf(returned)}>{percent(returned)}</b><span className="muted">기준 −{plainPercent(stopLoss, stopLoss % 1 ? 1 : 0)}{returned > -stopLoss ? `, ${number(returned + stopLoss, 2)}%p 남음` : ", 기준에 닿음"}</span></p>
          </section>
        )}
      </div>
      <ul className="debug-did" aria-live="polite">
        {now.length === 0 ? <li className="muted">이 봉에서는 한 일이 없어요.</li> : now.map((event, index) => <li key={index}><span className="muted">{timeLabel(walk.t)}</span> {sentenceOf(event)}</li>)}
      </ul>
    </div>
  );
}

function Judged({ condition }: { condition: JudgedCondition }) {
  const { passed, left, right, unit } = condition;
  return (
    <li className={classes("debug-condition", passed === true && "on")}>
      <i aria-hidden="true">{passed === true ? <Icon name="check" size={14} /> : passed === null ? "?" : null}</i>
      <span>
        <code>{condition.text}</code>
        <small><b>{passed === null ? EMPTY_VALUE : passed ? "켜짐" : "꺼짐"}</b>{left !== null || right !== null ? <> 왼쪽 {left === null ? EMPTY_VALUE : withUnit(left, unit)}, 오른쪽 {right === null ? EMPTY_VALUE : withUnit(right, unit)}</> : null}</small>
      </span>
    </li>
  );
}

// ------------------------------------------------------------------ 그때의 호가와 직전 시세

export function BookThen({ code, walk, feed }: { code: string; walk: Walk; feed: RangeFeed }) {
  const { t, at } = walk;
  const { data, error } = useLatest<Orderbook>(`${code}|${t}`, () => api.get("/api/orderbook", { code, t }));
  const { bars } = feed;
  const before = bars.prevClose[at];
  return (
    <div className="debug-panel book-panel">
      <h2>그때의 호가 <small className="muted">{data?.t ? timeLabel(data.t, true) : timeLabel(t)}</small></h2>
      {error ? <Empty title="호가를 읽지 못했어요">잠시 뒤 다른 봉으로 옮기면 다시 읽어요.</Empty>
        : data && data.asks === null && data.bids === null ? <Empty title="이때의 호가가 없어요">시세 서버가 이 종목의 이때 호가를 저장하지 않았어요.</Empty>
          : <OrderbookTable book={data} levels={5} marks={{ prevClose: before > 0 ? before : null, current: bars.close[at] }} />}
    </div>
  );
}

const RECENT = 60;

export function RecentBars({ walk, feed }: { walk: Walk; feed: RangeFeed }) {
  const { bars } = feed;
  const rows = Array.from({ length: Math.min(RECENT, walk.at + 1) }, (_, index) => walk.at - index);
  const day = dayOf(walk.t - 1);
  return (
    <div className="debug-panel">
      <h2>직전 시세 <small className="muted">{timeLabel(walk.t)}까지</small></h2>
      <div className="debug-scroll">
        <table className="table recent-table">
          <thead><tr><th>시각</th><th className="num">가격</th><th className="num">등락률</th><th className="num">거래량</th></tr></thead>
          <tbody>
            {rows.map((index) => {
              const before = bars.prevClose[index];
              const change = before > 0 ? ((bars.close[index] - before) / before) * 100 : null;
              return (
                <tr key={bars.t[index]}>
                  <td>{dayOf(bars.t[index] - 1) === day ? timeLabel(bars.t[index]) : momentLabel(bars.t[index])}</td>
                  <td className={`num ${toneOf(change)}`}>{number(bars.close[index])}</td><td className={`num ${toneOf(change)}`}>{percent(change)}</td><td className="num"><b>{number(bars.volume[index])}</b></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 아래쪽 탭

type FactTab = "orders" | "news" | "graph" | "code";
const factTab = createSavedStore<FactTab>("debug:tab", "orders");

export function FactPanel({ backtest, result, trade, check, unchecked, walk, events, market, strategy }: {
  backtest: Backtest; result: BacktestResult; trade: Trade; check: CheckResult | null; walk: Walk; events: OrderEvent[]; market: MarketThen[]; strategy: Strategy | null;
  /** 검사하는 프로그램을 불러오지 못했다. */
  unchecked: boolean;
}) {
  const { code } = trade;
  const leader = result.leader !== code ? result.leader : null;
  const tab = useStore(factTab);
  const known = useMemo(() => ordersKnownAt(events, walk.at), [events, walk.at]);
  return (
    <div className="debug-panel fact-panel">
      <Tabs
        label="그때의 사실" value={tab} onChange={(next) => factTab.set(next)}
        options={[{ value: "orders", label: <>주문·체결 <small className="muted">{number(known.length)}</small></> }, { value: "news", label: "함께 있던 일" }, { value: "graph", label: "지식 그래프" }, { value: "code", label: "코드" }]}
      />
      <div className="debug-scroll">
        {tab === "orders" && <OrdersThen known={known} result={result} t={walk.t} />}
        {tab === "news" && <EventsThen codes={leader ? [code, leader] : [code]} t={walk.t} market={market} />}
        {tab === "graph" && (!check && !unchecked ? <div className="graph-wait"><span className="spinner" /></div> : (
          <PastGraph
            code={code} leader={leader} usesRelations={check?.ok ? check.requirements.relations : null}
            buyT={trade.buy_t} sellT={trade.sell_t ?? timeAt(backtest.request.to, 20)} t={walk.t} playing={walk.playing}
          />
        ))}
        {tab === "code" && <CodeThen backtest={backtest} strategy={strategy} />}
      </div>
    </div>
  );
}

function OrdersThen({ known, result, t }: { known: ReturnType<typeof ordersKnownAt>; result: BacktestResult; t: number }) {
  if (known.length === 0) return <Empty title="아직 낸 주문이 없어요">이 봉까지 이 종목에 낸 주문이 없어요.</Empty>;
  const latest = known.find((order) => order.filled_t !== null);
  const note = latest ? slippageOf(latest) : null;
  return (
    <>
      <StrategyOrderTable orders={known} showStock={false} trades={result.trades} pickedT={t} />
      {note && <p className="muted fact-note">{note}</p>}
    </>
  );
}

const LOOK_BACK = 3;
const MOST = 1000; // 종목과 종류마다. 며칠 동안의 뉴스는 이보다 훨씬 적다

/** 그때까지 나온 뉴스와 공시, 그때의 시장(FE-DBG-08). 멈춘 때보다 뒤에 나온 것은 감춘다. */
function EventsThen({ codes, t, market }: { codes: string[]; t: number; market: MarketThen[] }) {
  const day = dayOf(t - 1);
  const from = dayStart(addDays(day, -LOOK_BACK));
  const to = dayStart(day) + 86_400;
  // 그날 하루치를 한 번에 읽어 두고, 봉을 옮길 때는 묻지 않고 가린다.
  const { data: parts } = useQuery(`debug-events|${codes.join()}|${day}`, () => readAllEvents(codes, { from, to }, MOST), { fresh: 600_000 });
  const found = useMemo(() => (parts ? joinEvents(parts) : []), [parts]).filter((item) => item.t <= t);
  return (
    <div className="events-then">
      <h3>그때의 시장</h3>
      {market.length === 0 ? <p className="muted">이때의 지수를 읽지 못했어요.</p> : (
        <ul className="market-then">{market.map((item) => <li key={item.name}><span className="muted">{item.name}</span> <b>{number(item.value, 2)}</b> <b className={toneOf(item.change)}>{percent(item.change)}</b>{item.closedDay && <span className="muted"> {shortDay(item.closedDay)} 마감</span>}</li>)}</ul>
      )}
      <h3>뉴스와 공시 <small className="muted">{momentLabel(t)}까지 {LOOK_BACK}일 동안 나온 것. 전략의 조건에는 없지만 그때 함께 있던 사실이에요.</small></h3>
      {!parts ? <span className="spinner" /> : (
        <>
          {found.length > 0 && (
            <ul className="news-then">
              {found.slice(0, LISTED).map((item) => (
                <li key={`${item.kind}:${item.code}:${item.t}:${item.title}`}>
                  <span className="badge">{EVENT_LABEL[item.kind]}</span>
                  <span className="muted">{momentLabel(item.t)}</span>
                  {codes.length > 1 && <span className="soft">{nameOf(item.code)}</span>}
                  {item.link ? <OutLink href={item.link}>{item.title}</OutLink> : <span>{item.title}</span>}
                </li>
              ))}
            </ul>
          )}
          {found.length > LISTED && <p className="muted small-text">가까운 {LISTED}건만 보여요. 모두 {number(found.length)}건이에요.</p>}
          <EventNotes notes={eventNotes(parts, found.length, "이때까지", from)} />
        </>
      )}
    </div>
  );
}
const LISTED = 100;

function CodeThen({ backtest, strategy }: { backtest: Backtest; strategy: Strategy | null }) {
  const restore = useRestoreCode(backtest);
  const changed = strategy !== null && strategy.source !== backtest.request.source;
  return (
    <div className="code-then">
      {(changed || strategy === null) && (
        <div className="notice"><span>{changed ? "그 뒤에 전략의 코드를 고쳤어요. 아래는 그때 돌린 코드예요." : "이 전략은 지웠어요. 아래는 그때 돌린 코드예요."}</span><span className="grow" /><button type="button" className="button small" onClick={() => void restore()}>이 코드로 새 전략 만들기</button></div>
      )}
      <CodeView source={backtest.request.source} label="그때의 코드" />
    </div>
  );
}
