import { withParams } from "./api";
import { showToast } from "./toast";
import { invalidate, peekQueryData, setQueryData } from "./query";
import { createStore } from "./store";
import { currentUser, signedIn } from "./user";
import type { Account, Alert, Backtest, LiveStrategy, Order, User } from "./types";

// 내 주문, 계좌, 켜 둔 전략, 백테스트 진행, 알림을 실시간으로 받는다.

export const KEYS = {
  account: "/api/account",
  live: "/api/live",
  alerts: "/api/alerts",
  connection: "/api/connection",
  constitution: "/api/constitution",
  strategies: "/api/strategies",
  backtests: "/api/backtests",
  watchlist: "/api/watchlist",
} as const;

/** 끊긴 사이에 바뀌었을 수 있는 것. 다시 이어지면 모두 새로 읽는다(FE-SHELL-10). */
const MAY_BE_MISSED = [...Object.values(KEYS), "/api/orders", "/api/community/"];

export const unreadAlerts = createStore(0);
/** 받아 준 연결이 살아 있는지. */
export const userLink = createStore<"connecting" | "open" | "lost">("connecting");

export interface BacktestProgress { id: number; status: Backtest["status"]; progress: number; queue_ahead: number | null; error: string | null }
export interface CommunityChange { code: string; post_id: number; what: "post" | "comment" | "like" | "delete" }

type Listener<T> = (value: T) => void;
const orderListeners = new Set<Listener<Order>>();
const backtestListeners = new Set<Listener<BacktestProgress>>();
const communityListeners = new Map<string, Set<Listener<CommunityChange>>>();
const graphsOnScreen = new Map<string, number>(); // 가운데 것의 id → 보고 있는 화면의 수

let socket: WebSocket | null = null;
let attempts = 0;
let timer: ReturnType<typeof setTimeout> | null = null;
let silence: ReturnType<typeof setTimeout> | null = null;
let wantedBy: number | null | undefined;

/** 로그인한 사람이 바뀌면 새로 잇는다. 쿠키가 연결할 때 한 번만 읽히기 때문이다. */
export function startUserSocket(): void {
  const connect = () => {
    const id = currentUser.get()?.id ?? null;
    if (currentUser.get() === undefined || id === wantedBy) return;
    wantedBy = id;
    const old = socket;
    socket = null;
    userLink.set("connecting");
    old?.close();
    open();
  };
  currentUser.subscribe(connect);
  connect();
}

function open(): void {
  if (timer) clearTimeout(timer);
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const next = new WebSocket(`${scheme}://${location.host}/ws/user`);
  socket = next;
  next.onopen = () => {
    announce();
    watchSilence(next);
  };
  next.onmessage = (event) => {
    watchSilence(next);
    receive(JSON.parse(event.data as string) as Record<string, unknown>);
  };
  next.onerror = () => next.close();
  next.onclose = () => {
    if (socket !== next) return;
    socket = null;
    attempts += 1;
    userLink.set("lost");
    timer = setTimeout(open, Math.min(10_000, 500 * 2 ** Math.min(attempts, 5)));
  };
}

/** 기다리지 않고 바로 다시 잇는다. */
export function reconnectUserSocket(): void {
  if (!socket && currentUser.get() !== undefined) open();
}

function watchSilence(current: WebSocket): void {
  if (silence) clearTimeout(silence);
  silence = setTimeout(() => current.close(), 15_000);
}

function announce(): void {
  if (socket?.readyState !== WebSocket.OPEN) return;
  socket.send(JSON.stringify({ type: "watch", community: [...communityListeners.keys()], graph: [...graphsOnScreen.keys()] }));
}

function receive(message: Record<string, unknown>): void {
  switch (message.type) {
    case "hello": // 받아 준 연결에만 온다. 창을 너무 많이 열면 열자마자 닫힌다
      if (attempts > 0) {
        invalidate((key) => MAY_BE_MISSED.some((path) => key.startsWith(path)));
        refreshGraphs([...graphsOnScreen.keys()]);
      }
      attempts = 0;
      userLink.set("open");
      meet(message.user as User | null);
      return;
    case "order": {
      const order = message.order as Order;
      for (const listener of [...orderListeners]) listener(order);
      invalidate((key) => key.startsWith("/api/orders") || key.startsWith("/api/live/") || key.startsWith(KEYS.constitution)); // 헌법의 답에는 오늘 쓴 금액도 있다
      return;
    }
    case "constitution": // 다른 창에서 한도를 바꾸거나 주문이 막혔다
      invalidate((key) => key.startsWith(KEYS.constitution));
      return;
    case "account":
      setQueryData<Account>(KEYS.account, message.account as Account);
      return;
    case "live": {
      const strategy = message.strategy as LiveStrategy;
      setQueryData<{ strategies: LiveStrategy[] }>(KEYS.live, (now) => {
        const others = (now?.strategies ?? []).filter((item) => item.id !== strategy.id);
        return { strategies: strategy.state === "on" ? [strategy, ...others] : [...others, strategy] };
      });
      return;
    }
    case "backtest": {
      const progress = message as unknown as BacktestProgress;
      for (const listener of [...backtestListeners]) listener(progress);
      if (progress.status !== "running") invalidate((key) => key.startsWith(KEYS.backtests));
      return;
    }
    case "alert": {
      const alert = message.alert as Alert;
      unreadAlerts.set(message.unread as number);
      if (peekQueryData(KEYS.alerts)) invalidate((key) => key.startsWith(KEYS.alerts));
      showToast(alert.title, alert.kind === "blocked" ? "warn" : "info", alert.link ? { to: alert.link, label: "보기" } : undefined);
      return;
    }
    case "community": {
      const change = message as unknown as CommunityChange;
      const set = communityListeners.get(change.code);
      if (set) for (const listener of [...set]) listener(change);
      return;
    }
    case "graph":
      refreshGraphs(message.changed as string[]);
  }
}

/** 서버가 꺼져 있을 때 화면을 열었거나 그사이 로그인이 끝났으면, 화면이 아는 사람과 서버가 아는 사람이 다르다. 서버를 따른다. */
function meet(user: User | null): void {
  wantedBy = user?.id ?? null;
  if ((currentUser.get()?.id ?? null) !== wantedBy) signedIn(user);
}

/** 바뀐 그래프를 다시 읽는다(관계 명세 10.4). 지난 시각을 물은 답은 바뀌지 않는다. */
function refreshGraphs(ids: string[]): void {
  const keys = ids.flatMap((id) => [withParams("/api/graph", { id }), ...(id.startsWith("company:") ? [withParams("/api/relations", { code: id.slice("company:".length) })] : [])]);
  invalidate((key) => keys.some((wanted) => key === wanted || key.startsWith(`${wanted}|`)));
}

export function onOrder(listener: Listener<Order>): () => void {
  orderListeners.add(listener);
  return () => orderListeners.delete(listener);
}

export function onBacktest(listener: Listener<BacktestProgress>): () => void {
  backtestListeners.add(listener);
  return () => backtestListeners.delete(listener);
}

/** 지금의 그래프를 보고 있는 동안 바뀌면 다시 읽게 한다. */
export function watchGraph(id: string): () => void {
  graphsOnScreen.set(id, (graphsOnScreen.get(id) ?? 0) + 1);
  announce();
  return () => {
    const left = (graphsOnScreen.get(id) ?? 1) - 1;
    if (left > 0) graphsOnScreen.set(id, left);
    else graphsOnScreen.delete(id);
    announce();
  };
}

export function watchCommunity(code: string, listener: Listener<CommunityChange>): () => void {
  const set = communityListeners.get(code) ?? new Set();
  set.add(listener);
  communityListeners.set(code, set);
  announce();
  return () => {
    set.delete(listener);
    if (set.size === 0) communityListeners.delete(code);
    announce();
  };
}
