import { useMemo, useState, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { classes, Segmented } from "@/components/ui";
import { momentLabel } from "@/lib/clock";
import { number, percent, signedWon, toneOf, won } from "@/lib/format";
import { nameOf, useStocks } from "@/lib/stocks";
import type { ExitReason, StrategyOrder, Trade } from "@/lib/types";

// 백테스트와 켜 둔 매매 전략이 함께 쓰는 거래 표와 주문 표.

export const EXIT_LABEL: Record<ExitReason, string> = { take_profit: "이익 실현", stop_loss: "손절", max_hold: "보유 시간 끝", sell: "파는 조건", open: "보유 중" };
const UNFILLED_LABEL: Record<string, string> = {
  no_price: "체결할 시세가 없었어요", end_of_data: "기간이 끝났어요", halted: "거래가 멈춰 있었어요", no_cash: "돈이 모자랐어요", no_shares: "팔 수 있는 주식이 없었어요",
  first_bar: "첫 봉이라 사지 않았어요", expired: "기다릴 시간이 끝났어요", invalid_price: "지정가가 호가 단위에 맞지 않았어요", price_limit: "지정가가 그날의 상한가나 하한가를 벗어났어요",
  cancelled: "체결되기 전에 취소했어요", blocked: "거래 헌법에 막혔어요", closed: "주문을 받지 않는 시간이었어요",
  stale_data: "판단이 늦어서 사지 않았어요", no_market: "시세를 받지 못했어요", not_found: "종목을 찾지 못했어요", bad_input: "주문할 수 없는 수량이나 가격이었어요",
};
export const unfilledText = (reason: string): string => UNFILLED_LABEL[reason] ?? reason;

/** 호가 단위에 맞지 않은 지정가에서 가장 가까운 맞는 가격(FE-VM-15). 모르면 null. */
export function nearText(order: Pick<StrategyOrder, "near_prices">): string | null {
  const near = (order.near_prices ?? []).filter((price): price is number => price !== null);
  return near.length > 0 ? `맞는 가격은 ${near.map((price) => won(price)).join("이나 ")}이에요` : null;
}

type SortKey = "no" | "code" | "buy_price" | "sell_price" | "exit" | "shares" | "pnl";
type Outcome = "all" | "won" | "lost";
const PAGE = 100;

export function sortTrades(trades: Trade[], key: SortKey, down: boolean): Trade[] {
  const value = (trade: Trade): string | number | null => (key === "code" ? nameOf(trade.code) : key === "exit" ? EXIT_LABEL[trade.exit] : trade[key]);
  return [...trades].sort((a, b) => {
    const left = value(a);
    const right = value(b);
    if (left === null || right === null) return left === right ? a.no - b.no : left === null ? 1 : -1; // 모르는 값은 늘 뒤로
    const order = typeof left === "string" ? left.localeCompare(String(right), "ko") : left - Number(right);
    return (down ? -order : order) || a.no - b.no;
  });
}

/**
 * 체결 시각은 그 체결이 든 1분봉의 끝난 시각으로 온다(FE-VM-15). 켜 둔 전략은 지금 흐르는 시간과 나란히 보므로
 * 그 1분이 시작한 때로 적는다. 그러지 않으면 방금 산 것이 아직 오지 않은 시각으로 보인다.
 */
export const fillLabel = (t: number, live: boolean): string => momentLabel(live ? t - 60 : t);

/** 거래 표(FE-BT-16). 정렬하고, 번 것·잃은 것·판 방법으로 거른다. live면 켜 둔 전략의 거래라서 새것부터 보여 준다. */
export function TradeTable({ trades, picked, onPick, action, showStock = true, live = false }: {
  trades: Trade[]; picked?: number | null; onPick?: (trade: Trade) => void; action?: (trade: Trade) => ReactNode; showStock?: boolean; live?: boolean;
}) {
  const [sort, setSort] = useState<{ key: SortKey; down: boolean }>({ key: "no", down: live });
  const [outcome, setOutcome] = useState<Outcome>("all");
  const [exit, setExit] = useState<ExitReason | "">("");
  const [shown, setShown] = useState(PAGE);
  useStocks(useMemo(() => [...new Set(trades.map((trade) => trade.code))], [trades]));
  const wins = trades.filter((trade) => trade.exit !== "open" && (trade.pnl ?? 0) > 0).length;
  const losses = trades.filter((trade) => trade.exit !== "open" && (trade.pnl ?? 0) < 0).length;
  const exits = [...new Set(trades.map((trade) => trade.exit))];
  const rows = useMemo(() => sortTrades(trades.filter((trade) => (
    (outcome === "all" || (trade.exit !== "open" && (outcome === "won" ? (trade.pnl ?? 0) > 0 : (trade.pnl ?? 0) < 0))) && (!exit || trade.exit === exit)
  )), sort.key, sort.down), [trades, outcome, exit, sort]);
  const withMarket = trades.some((trade) => trade.market_buy_pct !== null || trade.market_sell_pct !== null);
  const head = (key: SortKey, label: string, right = false) => (
    <th className={right ? "num" : undefined} aria-sort={sort.key === key ? (sort.down ? "descending" : "ascending") : "none"}>
      <button type="button" className="sort-button" onClick={() => setSort((now) => ({ key, down: now.key === key ? !now.down : key !== "no" && key !== "code" && key !== "exit" }))}>
        {label} <Icon name={sort.key === key && !sort.down ? "up" : "down"} size={12} />
      </button>
    </th>
  );
  return (
    <div className="trade-table">
      <div className="table-tools">
        <Segmented
          label="거래 거르기" value={outcome} onChange={setOutcome}
          options={[{ value: "all", label: `전체 ${trades.length}` }, { value: "won", label: `번 거래 ${wins}` }, { value: "lost", label: `잃은 거래 ${losses}` }]}
        />
        <select className="select small" aria-label="판 방법" value={exit} onChange={(event) => setExit(event.target.value as ExitReason | "")}>
          <option value="">판 방법 모두</option>
          {exits.map((reason) => <option key={reason} value={reason}>{EXIT_LABEL[reason]}</option>)}
        </select>
      </div>
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr>
              {head("no", "번호")}
              {showStock && head("code", "종목")}
              {head("buy_price", "산 가격", true)}
              {head("sell_price", "판 가격", true)}
              {head("exit", "판 방법")}
              {head("shares", "수량", true)}
              {head("pnl", "손익", true)}
              {withMarket && <th className="num">시장 <small className="faint">살 때 · 팔 때</small></th>}
              {action && <th><span className="visually-hidden">할 일</span></th>}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, shown).map((trade) => (
              <tr key={trade.no} className={classes(picked === trade.no && "picked", onPick && "pickable")} aria-current={picked === trade.no || undefined} onClick={onPick && (() => onPick(trade))}>
                <td className="muted">{trade.no}</td>
                {showStock && <td>{nameOf(trade.code)}</td>}
                <td className="num">{won(trade.buy_price)}<small>{fillLabel(trade.buy_t, live)}</small></td>
                <td className="num">{trade.sell_price === null ? "–" : won(trade.sell_price)}{trade.sell_t !== null && <small>{fillLabel(trade.sell_t, live)}</small>}</td>
                <td>{EXIT_LABEL[trade.exit]}</td>
                <td className="num">{number(trade.shares)}주</td>
                <td className="num"><b className={toneOf(trade.pnl)}>{signedWon(trade.pnl)}</b><small className={toneOf(trade.pnl_pct)}>{percent(trade.pnl_pct)}</small></td>
                {withMarket && <td className="num"><span className={toneOf(trade.market_buy_pct)}>{percent(trade.market_buy_pct)}</span><small className={toneOf(trade.market_sell_pct)}>{percent(trade.market_sell_pct)}</small></td>}
                {action && <td className="num">{action(trade)}</td>}
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={9} className="muted center">여기에 맞는 거래가 없어요</td></tr>}
          </tbody>
        </table>
      </div>
      {rows.length > shown && <button type="button" className="button small more" onClick={() => setShown(shown + PAGE)}>더 보기 ({number(rows.length - shown)}개 남음)</button>}
    </div>
  );
}

/** 전략이 낸 주문(FE-BT-17, FE-MY-06). 체결되지 않은 것도 까닭과 함께 보여 준다. */
export function StrategyOrderTable({ orders, onPick, pickedT, showStock = true, trades, live = false }: {
  orders: StrategyOrder[]; onPick?: (order: StrategyOrder) => void; pickedT?: number | null; showStock?: boolean; live?: boolean;
  /** 있으면 매도 주문에 그 거래의 손익을 붙인다. */
  trades?: Trade[];
}) {
  const [shown, setShown] = useState(PAGE);
  useStocks(useMemo(() => [...new Set(orders.map((order) => order.code))], [orders]));
  const profits = useMemo(() => new Map(trades?.map((trade) => [trade.no, trade.pnl])), [trades]);
  const pnlOf = (order: StrategyOrder) => (order.trade_no === null ? null : profits.get(order.trade_no) ?? null);
  return (
    <div className="trade-table">
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th>시각</th>{showStock && <th>종목</th>}<th>구분</th><th className="num">수량</th><th className="num">체결 가격</th><th>이유</th><th>상태</th>
              {trades && <th className="num">손익</th>}<th className="num">수수료와 세금</th>
            </tr>
          </thead>
          <tbody>
            {orders.slice(0, shown).map((order, index) => (
              <tr key={order.id != null ? `${order.id}:${order.filled_t}` : `${order.ordered_t}:${order.code}:${index}`} className={classes(onPick && "pickable", pickedT !== undefined && (order.ordered_t === pickedT || order.filled_t === pickedT) && "picked")} onClick={onPick && (() => onPick(order))}>
                <td>{order.filled_t === null ? momentLabel(order.ordered_t) : fillLabel(order.filled_t, live)}</td>
                {showStock && <td>{nameOf(order.code)}</td>}
                <td><b className={order.side === "buy" ? "up" : "down"}>{order.side === "buy" ? "매수" : "매도"}</b><small>{order.order_type === "limit" ? `지정가 ${number(order.limit_price)}` : "시장가"}</small></td>
                <td className="num">{number(order.shares)}주</td>
                <td className="num">{order.price === null ? "–" : won(order.price)}</td>
                <td>
                  {order.reason === "stop_loss" ? "손절" : order.side === "buy" ? "사는 조건" : "파는 조건"}
                  {order.had_gap && <small title="판단할 때까지 받지 못한 체결이 있었어요. 나중에 채워져도 이미 낸 주문은 바꾸지 않아요.">빠진 체결이 있던 봉</small>}
                </td>
                <td>{order.filled_t !== null ? "체결" : order.unfilled ? <span className="muted">{unfilledText(order.unfilled)}{nearText(order) && <small>{nearText(order)}</small>}</span> : <span className="muted">기다리는 중{order.expires_t !== null && <small>{momentLabel(order.expires_t)}까지</small>}</span>}</td>
                {trades && <td className={`num ${toneOf(pnlOf(order))}`}>{order.side === "sell" ? signedWon(pnlOf(order)) : ""}</td>}
                <td className="num">{order.fee === null && order.tax === null ? "–" : won((order.fee ?? 0) + (order.tax ?? 0))}</td>
              </tr>
            ))}
            {orders.length === 0 && <tr><td colSpan={9} className="muted center">낸 주문이 없어요</td></tr>}
          </tbody>
        </table>
      </div>
      {orders.length > shown && <button type="button" className="button small more" onClick={() => setShown(shown + PAGE)}>더 보기 ({number(orders.length - shown)}개 남음)</button>}
    </div>
  );
}
