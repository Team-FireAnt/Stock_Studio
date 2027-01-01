import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "@/components/link";
import { Icon } from "@/components/Icon";
import { classes, InfoTip, NumberField, Problem, Segmented, Skeleton } from "@/components/ui";
import { api, ApiError, reasonOf } from "@/lib/api";
import { marketState, takesOrders, timeLabel } from "@/lib/clock";
import { isValidPrice, number, percent, plainPercent, shares as sharesText, signedWon, snapPrice, stepPrice, toneOf, won } from "@/lib/format";
import { useQuote } from "@/lib/market-socket";
import { useLiveStock } from "@/lib/stocks";
import { createStore, useStore, type Store } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { Constitution, Order, Side } from "@/lib/types";
import { useLoginPath, useUser } from "@/lib/user";
import { AccountBadge, useConnection, useLiveAccount } from "@/strategy/account";
import { buyableShares, marketBuyPrice, orderProblem, ratioShares, sharesFor, toRequest } from "./orderMath";
import { afterOrder, cancelOrder, isOpen, OPEN_STATUSES, ORDER_STATUS, useConstitution, useOrders } from "./orders";
import { useStockDetail } from "./detail";

/** 호가를 누르거나 내 투자에서 매수·매도를 눌러 온 값. 주문 창이 받아 칸을 채운다. */
export interface OrderHint { side?: Side; price?: number | null; shares?: number | null; at: number }
export const createOrderHint = (): Store<OrderHint | null> => createStore<OrderHint | null>(null);

type Mode = Side | "manage";
const RATIOS: [label: string, ratio: number][] = [["10%", 0.1], ["25%", 0.25], ["50%", 0.5], ["최대", 1]];

export function OrderPanel({ code, hint }: { code: string; hint: Store<OrderHint | null> }) {
  const user = useUser();
  const login = useLoginPath();
  const stock = useLiveStock(code);
  const detail = useStockDetail(code).data;
  const state = useStore(marketState);
  const account = useLiveAccount();
  const connection = useConnection().data;
  const given = useStore(hint);
  const [conditional, setConditional] = useState(false);
  const [mode, setMode] = useState<Mode>("buy");
  const [type, setType] = useState<"limit" | "market">("limit");
  /** 직접 정한 가격. undefined면 아직 손대지 않아서 지금 가격을 따라가고, null이면 비워 둔 것이다. */
  const [typed, setPrice] = useState<number | null | undefined>(undefined);
  const [shares, setShares] = useState<number | null>(null);
  const [total, setTotal] = useState<number | null>(null);
  const [trigger, setTrigger] = useState<number | null>(null);
  const [note, setNote] = useState<ReactNode>(null);
  const [busy, setBusy] = useState(false);
  const sharesBox = useRef<HTMLInputElement>(null);
  const side: Side = mode === "sell" ? "sell" : "buy";

  const price = typed === undefined ? stock?.price ?? null : typed;
  // 수량이 정해지면 가격을 멈춘다. 계속 따라가면 총 금액이 저절로 바뀐다. 저장해 둔 옛 가격에서 멈추지 않게 실시간 가격이 온 뒤에 멈춘다.
  const arrived = useQuote(code) !== undefined;
  useEffect(() => {
    if (typed === undefined && shares !== null && arrived && price !== null) setPrice(price);
  }, [typed, shares, arrived, price]);

  useEffect(() => {
    if (!given) return;
    if (given.side) setMode(given.side);
    else setMode((now) => (now === "manage" ? "buy" : now));
    if (given.price != null) {
      setType("limit");
      setPrice(given.price);
    }
    if (given.side) {
      setShares(given.shares ?? null);
      setTotal(null);
      setConditional(false);
      if (given.shares == null) sharesBox.current?.focus();
    }
    setNote(null);
  }, [given]);

  const holding = account.data?.holdings.find((item) => item.code === code);
  const basis = type === "limit" ? price : side === "buy" ? marketBuyPrice(stock?.price ?? null) : stock?.price ?? null;
  const most = side === "buy" ? buyableShares(account.data?.orderable_cash, basis) : account.data ? holding?.orderable_shares ?? 0 : null;
  const draft = { code, side, type, price, shares, conditional, trigger };
  const problem = orderProblem(draft, { most, upper: detail?.upper_limit ?? null, lower: detail?.lower_limit ?? null });
  const open = takesOrders(state);
  const amount = shares !== null && basis ? shares * basis : null;

  const snap = (value: number | null, set: (next: number) => void) => {
    if (value === null || isValidPrice(value)) return;
    const next = snapPrice(value);
    set(next);
    setNote(`${number(value)}원은 호가 단위에 맞지 않아서 ${number(next)}원으로 맞췄어요.`);
  };
  const submit = async () => {
    if (problem || busy) {
      if (problem) setNote(problem);
      return;
    }
    if (type === "limit" && price !== null && !isValidPrice(price)) return snap(price, setPrice);
    setBusy(true);
    setNote(null);
    try {
      const order = await api.post<Order>("/api/orders", toRequest(draft));
      const what = `${order.name} ${side === "buy" ? "매수" : "매도"}`;
      const text = order.status === "filled" ? `${what} ${number(order.filled_shares)}주가 ${number(order.avg_price)}원에 체결됐어요.`
        : order.status === "partial" ? `${what} ${number(order.shares)}주 가운데 ${number(order.filled_shares)}주가 먼저 체결됐어요.`
          : order.status === "armed" ? `${number(order.trigger_price)}원에 닿으면 ${what} 주문을 내요.`
            : order.status === "rejected" || order.status === "cancelled" ? order.reason ?? "주문이 체결되지 않았어요." : `${what} 주문을 냈어요.`;
      showToast(text, order.status === "rejected" || order.status === "cancelled" ? "warn" : "good");
      // 낸 주문의 값을 남기면 반대쪽으로 바꿨을 때 엉뚱한 가격으로 또 내기 쉽다. 가격은 지금 가격에서 다시 시작한다.
      setShares(null);
      setTotal(null);
      setTrigger(null);
      setPrice(undefined);
    } catch (error) {
      const near = error instanceof ApiError ? (error.body?.near as number[] | undefined) : undefined;
      setNote(<>{reasonOf(error)}{near && <span className="chip-row">{near.map((value) => <button key={value} type="button" className="chip small" onClick={() => { setPrice(value); setNote(null); }}>{number(value)}원</button>)}</span>}</>);
    } finally {
      setBusy(false);
      afterOrder();
    }
  };

  return (
    <div className="order-panel">
      <div className="order-kind">
        <button type="button" aria-pressed={!conditional} onClick={() => setConditional(false)}>일반주문</button>
        <button type="button" aria-pressed={conditional} onClick={() => { setConditional(true); setMode((now) => (now === "manage" ? "buy" : now)); }}>조건주문</button>
        <span className="grow" />
        <AccountBadge />
      </div>
      <div className="order-side" role="group" aria-label="주문 종류">
        <button type="button" className="buy" aria-pressed={mode === "buy"} onClick={() => setMode("buy")}>매수</button>
        <button type="button" className="sell" aria-pressed={mode === "sell"} onClick={() => setMode("sell")}>매도</button>
        <button type="button" aria-pressed={mode === "manage"} onClick={() => setMode("manage")}>정정·취소</button>
      </div>
      {mode === "manage" ? <ManageOrders code={code} /> : (
        <>
          <div className="order-form">
            {conditional && (
              <Line label="조건 가격">
                <NumberField label="조건 가격" placeholder="가격 입력" unit="원" value={trigger} onChange={setTrigger} step={(value, direction) => stepPrice(value ?? stock?.price ?? 0, direction)} min={1} />
                <small className="muted">이 가격에 닿으면 주문해요</small>
              </Line>
            )}
            <Line label={<>{side === "buy" ? "매수" : "매도"} 가격 <InfoTip label="가격을 정하는 두 가지">{"지정가: 적은 가격이나 그보다 좋은 가격에만 체결돼요. 닿을 때까지 그날 20시까지 기다려요.\n시장가: 지금 나와 있는 호가부터 차례로 바로 체결돼요. 10단을 다 채우고 남은 수량은 취소돼요." + (connection?.kind === "real" ? "" : "\n\n모의 계좌에서는 같은 가격에 먼저 줄 선 주문을 알 수 없어서, 지정가가 실제보다 일찍 체결될 수 있어요.")}</InfoTip></>}>
              <Segmented wide label="지정가와 시장가" value={type} onChange={setType} options={[{ value: "limit", label: "지정가" }, { value: "market", label: "시장가" }]} />
              {type === "limit"
                ? <div onBlur={() => snap(price, setPrice)}><NumberField label={`${side === "buy" ? "매수" : "매도"} 가격`} placeholder="가격 입력" unit="원" value={price} onChange={setPrice} step={(value, direction) => stepPrice(value ?? stock?.price ?? 0, direction)} min={1} onEnter={() => void submit()} /></div>
                : <small className="muted">지금 나와 있는 호가부터 차례로 체결돼요</small>}
            </Line>
            <Line label="수량">
              <NumberField label="수량" placeholder="수량 입력" unit="주" inputRef={sharesBox} value={shares} onChange={(value) => { setShares(value); setTotal(null); }} onEnter={() => void submit()} />
              <div className="order-ratios">
                {RATIOS.map(([label, ratio]) => <button key={label} type="button" disabled={!most} onClick={() => { setShares(ratioShares(most, ratio)); setTotal(null); }}>{label}</button>)}
              </div>
            </Line>
            <Line label="총 주문 금액">
              <NumberField
                label="총 주문 금액" placeholder="금액 입력" unit="원" buttons={false} value={total ?? (amount === null ? null : Math.round(amount))}
                onChange={(value) => { setTotal(value); setShares(sharesFor(value, basis)); }}
              />
              {user && (side === "buy"
                ? <small className="muted">주문 가능 금액 <b>{won(account.data?.orderable_cash)}</b></small>
                : <small className="muted">팔 수 있는 수량 <b>{sharesText(account.data ? holding?.orderable_shares ?? 0 : null)}</b></small>)}
            </Line>
            {side === "sell" && holding && (
              <Line label="보유">
                <small className="muted">평균 {number(holding.avg_price)}원 <b className={toneOf(holding.pnl)}>{signedWon(holding.pnl)} ({percent(holding.pnl_pct)})</b></small>
              </Line>
            )}
            <LimitsLine />
          </div>
          <div className="order-foot">
            {note && <div className="notice warn" role="status"><Icon name="info" size={18} /><span>{note}</span></div>}
            {!open && <div className="order-closed"><Icon name="clock" size={18} /><span>{closedReason(state?.holiday ?? null, state?.next_open_t ?? null, connection?.kind === "real")}</span></div>}
            {user === null ? (
              <Link to={login} className="order-submit neutral">로그인하고 주문하기</Link>
            ) : (
              <button type="button" className={classes("order-submit", side)} disabled={!open || busy || user === undefined} aria-disabled={problem !== null} onClick={() => void submit()}>
                {busy ? "주문하는 중" : conditional ? `${side === "buy" ? "매수" : "매도"} 조건 걸기` : side === "buy" ? "매수하기" : "매도하기"}
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function closedReason(holiday: string | null, nextOpen: number | null, real: boolean): string {
  const next = nextOpen ? ` 다음에는 ${timeLabel(nextOpen)}부터 받아요.` : "";
  if (holiday) return `쉬는 날이라 주문을 받지 않아요(${holiday}).${next}`;
  return real ? `지금은 주문을 받지 않는 시간이에요.${next}` : "주문을 받는 시간이 아니에요. 모의 주문은 08:00부터 20:00까지 받아요.";
}

function Line({ label, children }: { label: ReactNode; children: ReactNode }) {
  return <div className="order-line"><span className="order-label">{label}</span><div>{children}</div></div>;
}

const RULES: { key: keyof Constitution["limits"]; label: string; text: (value: number, used: Constitution["used"]) => string }[] = [
  { key: "daily_buy", label: "하루 매수", text: (value, used) => `${won(value)} 가운데 ${won(used.daily_buy)} 썼어요` },
  { key: "daily_loss", label: "하루 손실", text: (value, used) => `${won(value)} 가운데 ${won(used.daily_loss)}` },
  { key: "order_amount", label: "한 번 주문", text: (value) => `${won(value)}까지` },
  { key: "stock_weight_pct", label: "한 종목 비중", text: (value) => `${plainPercent(value, 0)}까지` },
  { key: "repeat_seconds", label: "되풀이 주문", text: (value) => `${number(value)}초 뒤부터` },
];

/** 오늘 남은 거래 헌법 한도. */
function LimitsLine() {
  const { data } = useConstitution();
  if (!data) return null;
  const set = RULES.filter((rule) => data.limits[rule.key] !== null);
  const share = data.limits.daily_buy ? Math.min(1, data.used.daily_buy / data.limits.daily_buy) : null;
  return (
    <div className="order-limits">
      <span className="row">
        <Link to="/my/constitution">거래 헌법</Link>
        <InfoTip label="거래 헌법">
          {set.length === 0 ? "정해 둔 한도가 없어요. 내 투자의 거래 헌법에서 정해요." : <dl className="kv">{set.map((rule) => [<dt key={rule.key}>{rule.label}</dt>, <dd key={`${rule.key}-v`}>{rule.text(data.limits[rule.key]!, data.used)}</dd>])}</dl>}
        </InfoTip>
        <span className="grow" />
        {share !== null && <small className="muted">오늘 매수 한도의 {plainPercent(share * 100, 0)} 썼어요</small>}
      </span>
      {share !== null && <div className="progress"><span style={{ width: `${share * 100}%` }} /></div>}
    </div>
  );
}

/** 이 종목의 기다리는 주문을 고치고 취소한다. */
function ManageOrders({ code }: { code: string }) {
  const user = useUser();
  const login = useLoginPath();
  const query = useOrders({ code, status: OPEN_STATUSES, limit: 50 });
  const [editing, setEditing] = useState<number | null>(null);
  const orders = useMemo(() => (query.data?.orders ?? []).filter(isOpen), [query.data]);
  if (user === null) return <div className="empty"><strong>로그인하면 내 주문을 볼 수 있어요</strong><Link to={login} className="button small">로그인</Link></div>;
  if (!query.data) return query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <div className="card-pad"><Skeleton rows={3} height={48} /></div>;
  if (orders.length === 0) return <div className="empty"><strong>기다리는 주문이 없어요</strong><span>체결됐거나 취소된 주문은 <Link to="/my/orders" className="link">내 투자</Link>에서 봐요.</span></div>;
  return (
    <ul className="order-list">
      {orders.map((order) => (
        <li key={order.id}>
          <div className="row">
            <b className={order.side === "buy" ? "up" : "down"}>{order.side === "buy" ? "매수" : "매도"}</b>
            <b>{order.order_type === "limit" ? `${number(order.limit_price)}원` : "시장가"}</b>
            <span className="grow" />
            <span className={classes("badge", ORDER_STATUS[order.status].tone)}>{ORDER_STATUS[order.status].label}</span>
          </div>
          <div className="muted small-text">
            {timeLabel(order.ordered_t, true)} · {number(order.filled_shares)}/{number(order.shares)}주 체결
            {order.trigger_price !== null && ` · ${number(order.trigger_price)}원에 닿으면`}
            {order.source === "strategy" && ` · 전략 ${order.strategy_name ?? ""}`}
          </div>
          {editing === order.id ? <EditOrder order={order} onDone={() => setEditing(null)} /> : (
            <div className="row">
              {order.order_type === "limit" && order.source === "user" && <button type="button" className="button small grow" onClick={() => setEditing(order.id)}>정정</button>}
              <button type="button" className="button small danger grow" onClick={() => void cancelOrder(order)}>취소</button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

function EditOrder({ order, onDone }: { order: Order; onDone: () => void }) {
  const [price, setPrice] = useState(order.limit_price);
  const [shares, setShares] = useState<number | null>(order.shares);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (price === null || shares === null || shares <= order.filled_shares) {
      setProblem(shares !== null && shares <= order.filled_shares ? `이미 ${number(order.filled_shares)}주가 체결됐어요. 그보다 많게 적어 주세요.` : "가격과 수량을 적어 주세요.");
      return;
    }
    setBusy(true);
    try {
      await api.put(`/api/orders/${order.id}`, { limit_price: isValidPrice(price) ? price : snapPrice(price), shares });
      showToast("주문을 고쳤어요.", "good");
      onDone();
    } catch (error) {
      setProblem(reasonOf(error));
    } finally {
      setBusy(false);
      afterOrder();
    }
  };
  return (
    <div className="order-edit">
      <NumberField small label="고칠 가격" unit="원" value={price} onChange={setPrice} step={(value, direction) => stepPrice(value ?? 0, direction)} min={1} />
      <NumberField small label="고칠 수량" unit="주" value={shares} onChange={setShares} min={1} />
      {problem && <p className="up small-text">{problem}</p>}
      <div className="row">
        <button type="button" className="button small grow" onClick={onDone}>닫기</button>
        <button type="button" className="button small primary grow" disabled={busy} onClick={() => void save()}>고치기</button>
      </div>
    </div>
  );
}
