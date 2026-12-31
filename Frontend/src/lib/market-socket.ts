import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { marketState, syncClock } from "./clock";
import { createStore } from "./store";
import type { BarRow, IndexValue, MarketState, Orderbook, TickRow } from "./types";

// 시세 WebSocket은 창마다 하나다. 화면마다 보는 종목을 모아 한 번에 알린다(FE-TICK-09, 10, 12).

export type TickMessage =
  | { kind: "ticks" | "fill"; rows: TickRow[] }
  | { kind: "snapshot"; rows: TickRow[]; cum: number };
export interface MinuteBars { rows: BarRow[]; cum: number | null }
/** `change_pct`가 null이면 전일 종가로 계산한다. 틱에는 등락률이 없다. */
export interface Quote { price: number | null; change_pct: number | null; volume: number | null; value: number | null; t: number | null }
export type LinkState = "idle" | "connecting" | "open" | "lost" | "refused";

const LIMITS = { ticks: 20, quotes: 200, orderbook: 20 };
const SILENCE = 3500; // 서버는 1초마다 alive를 보낸다. 3초 넘게 조용하면 끊긴 것이다
const RETRY = [300, 1000, 2000, 5000];
const REFUSED = 4429; // 연결이 너무 많아 받지 않았다. 까닭은 닫기 전에 error로 온다
const REFUSED_WAIT = 30_000;

class Watch<Message> {
  private readonly listeners = new Map<string, Set<(message: Message) => void>>();
  add(code: string, listener: (message: Message) => void): void {
    const set = this.listeners.get(code) ?? new Set();
    this.listeners.delete(code); // 나중에 본 종목이 뒤로 간다. 한도를 넘으면 오래된 것부터 뺀다
    this.listeners.set(code, set);
    set.add(listener);
  }
  remove(code: string, listener: (message: Message) => void): void {
    const set = this.listeners.get(code);
    set?.delete(listener);
    if (set?.size === 0) this.listeners.delete(code);
  }
  send(code: string, message: Message): void {
    const set = this.listeners.get(code);
    if (set) for (const listener of [...set]) listener(message);
  }
  codes(limit: number): string[] {
    return [...this.listeners.keys()].slice(-limit);
  }
  get size(): number {
    return this.listeners.size;
  }
}

const closeBefore = (index: IndexValue | undefined): number | null => (index?.value != null && index.change != null ? index.value - index.change : null);

/**
 * 지수의 값은 실시간으로 오고, 하루의 선과 오르고 내린 종목 수와 거래대금은 따로 읽는다. 둘을 이름마다 하나로 합친다.
 * 읽는 사이에 더 새로운 값이 실시간으로 왔으면 그 값을 남긴다. 실시간 값에는 전일 대비가 없어서 여기서 맞춘다.
 */
export function mergeIndices(now: IndexValue[], fresh: IndexValue[]): IndexValue[] {
  const merged = new Map(now.map((index) => [index.name, index]));
  for (const index of fresh) {
    const old = merged.get(index.name);
    const next: IndexValue = { ...old, ...index };
    if (old && (old.t ?? 0) > (index.t ?? 0)) Object.assign(next, { value: old.value, change_pct: old.change_pct, t: old.t });
    const before = closeBefore(index) ?? closeBefore(old);
    if (next.value !== null && before !== null) next.change = Math.round((next.value - before) * 100) / 100;
    merged.set(index.name, next);
  }
  return [...merged.values()];
}

class MarketSocket {
  readonly link = createStore<LinkState>("idle");
  readonly indices = createStore<IndexValue[]>([]);
  /** 서버가 받아 주지 않은 까닭. `link`가 "refused"일 때만 본다. */
  refusal = "";
  private socket: WebSocket | null = null;
  private readonly ticks = new Watch<TickMessage>();
  private readonly books = new Watch<Orderbook>();
  private readonly bars = new Watch<MinuteBars>();
  private readonly quoteListeners = new Watch<Quote>();
  private readonly quotes = new Map<string, Quote>();
  private readonly reconnected = new Set<() => void>();
  private announce: ReturnType<typeof setTimeout> | null = null;
  private silence: ReturnType<typeof setTimeout> | null = null;
  private retry: ReturnType<typeof setTimeout> | null = null;
  private attempts = 0;
  private everOpened = false;
  private announced = "";

  start(): void {
    if (this.socket || typeof WebSocket === "undefined") return;
    if (this.link.get() === "idle") this.link.set("connecting");
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${location.host}/ws/market`);
    this.socket = socket;
    socket.onopen = () => {
      this.announced = "";
      this.sendWatch();
      this.listenForSilence();
    };
    socket.onmessage = (event) => {
      this.listenForSilence();
      try {
        this.receive(JSON.parse(event.data as string) as Record<string, unknown>);
      } catch (error) {
        console.error("시세 메시지를 읽지 못했다", error);
      }
    };
    socket.onclose = (event) => this.lost(socket, event.code === REFUSED);
    socket.onerror = () => socket.close();
  }

  /** 서버는 받아 준 연결에만 hello를 보낸다. 열리자마자 이어졌다고 보면, 받아 주지 않는 서버에 쉬지 않고 다시 붙게 된다. */
  private accepted(): void {
    this.attempts = 0;
    this.link.set("open");
    if (this.everOpened) for (const listener of [...this.reconnected]) listener();
    this.everOpened = true;
  }

  private lost(socket: WebSocket, refused = false): void {
    if (this.socket !== socket) return;
    this.socket = null;
    if (this.silence) clearTimeout(this.silence);
    this.link.set(refused ? "refused" : "lost");
    const wait = refused ? REFUSED_WAIT : RETRY[Math.min(this.attempts, RETRY.length - 1)];
    this.attempts += 1;
    if (this.retry) clearTimeout(this.retry);
    this.retry = setTimeout(() => this.start(), wait);
  }

  /** 바로 다시 잇는다. 창으로 돌아왔을 때 쓴다. */
  reconnectNow(): void {
    if (this.socket) return;
    if (this.retry) clearTimeout(this.retry);
    this.attempts = 0;
    this.start();
  }

  private listenForSilence(): void {
    if (this.silence) clearTimeout(this.silence);
    const socket = this.socket;
    this.silence = setTimeout(() => {
      if (socket && this.socket === socket) {
        socket.close();
        this.lost(socket);
      }
    }, SILENCE);
  }

  private receive(message: Record<string, unknown>): void {
    switch (message.type) {
      case "hello":
      case "market": {
        const state = message.state as MarketState;
        syncClock(state.t);
        marketState.set(state);
        if (message.type === "hello") this.accepted();
        return;
      }
      case "alive":
        syncClock(message.t as number);
        return;
      case "ticks":
      case "fill": {
        const byCode = new Map<string, TickRow[]>();
        for (const row of message.rows as TickRow[]) {
          const rows = byCode.get(row[0]);
          if (rows) rows.push(row);
          else byCode.set(row[0], [row]);
        }
        for (const [code, rows] of byCode) {
          this.ticks.send(code, { kind: message.type, rows });
          if (message.type === "ticks") this.follow(code, rows.at(-1));
        }
        return;
      }
      case "snapshot": {
        const rows = message.rows as TickRow[];
        this.ticks.send(message.code as string, { kind: "snapshot", rows, cum: message.cum_volume as number });
        this.follow(message.code as string, rows.at(-1));
        return;
      }
      case "bars":
        this.bars.send(message.code as string, { rows: message.rows as BarRow[], cum: (message.cum_volume as number | null) ?? null });
        return;
      case "quotes":
        for (const row of message.rows as [string, number | null, number | null, number | null, number | null, number | null][]) {
          this.setQuote(row[0], { price: row[1], change_pct: row[2], volume: row[3], value: row[4], t: row[5] });
        }
        return;
      case "orderbook":
        this.books.send(message.code as string, message as unknown as Orderbook);
        return;
      case "indices": {
        this.indices.set((now) => mergeIndices(now, message.indices as IndexValue[]));
        return;
      }
      case "error":
        this.refusal = String(message.message);
        console.warn("시세 서버의 알림:", message.message);
        return;
    }
  }

  private setQuote(code: string, quote: Quote): void {
    this.quotes.set(code, quote);
    this.quoteListeners.send(code, quote);
  }

  /** 틱을 받는 종목은 1초에 한 번 오는 현재가를 기다리지 않는다. 그래야 머리의 가격과 차트의 가격이 같다. */
  private follow(code: string, row: TickRow | undefined): void {
    const now = this.quotes.get(code);
    if (!row || (now?.t && now.t > row[1])) return;
    this.setQuote(code, { price: row[2], change_pct: null, volume: row[4], value: now?.value ?? null, t: row[1] });
  }

  private planWatch(): void {
    if (this.announce) return;
    this.announce = setTimeout(() => {
      this.announce = null;
      this.sendWatch();
    }, 40);
  }

  private sendWatch(): void {
    if (this.socket?.readyState !== WebSocket.OPEN) return;
    const text = JSON.stringify({
      type: "watch",
      ticks: this.ticks.codes(LIMITS.ticks),
      quotes: this.quoteListeners.codes(LIMITS.quotes),
      orderbook: this.books.codes(LIMITS.orderbook),
    });
    if (text === this.announced) return;
    this.announced = text;
    this.socket.send(text);
  }

  private watch<Message>(watch: Watch<Message>, code: string, listener: (message: Message) => void): () => void {
    watch.add(code, listener);
    this.planWatch();
    return () => {
      watch.remove(code, listener);
      this.planWatch();
    };
  }

  watchTicks(code: string, listener: (message: TickMessage) => void): () => void {
    return this.watch(this.ticks, code, listener);
  }
  watchOrderbook(code: string, listener: (book: Orderbook) => void): () => void {
    return this.watch(this.books, code, listener);
  }
  watchQuote(code: string, listener: (quote: Quote) => void): () => void {
    return this.watch(this.quoteListeners, code, listener);
  }
  /** 방금 끝났거나 고쳐진 1분봉. 틱을 보는 종목만 온다. */
  onMinuteBars(code: string, listener: (bars: MinuteBars) => void): () => void {
    this.bars.add(code, listener);
    return () => this.bars.remove(code, listener);
  }
  onReconnect(listener: () => void): () => void {
    this.reconnected.add(listener);
    return () => this.reconnected.delete(listener);
  }
  quoteOf(code: string): Quote | undefined {
    return this.quotes.get(code);
  }
}

export const marketSocket = new MarketSocket();

/** 묶은 현재가. 화면에 보이는 줄에서만 부른다. `visible`이 false면 받지 않는다. */
export function useQuote(code: string | null, visible = true): Quote | undefined {
  const subscribe = useCallback(
    (listener: () => void) => (code && visible ? marketSocket.watchQuote(code, listener) : () => {}),
    [code, visible],
  );
  return useSyncExternalStore(subscribe, () => (code ? marketSocket.quoteOf(code) : undefined));
}

/** 여러 종목의 묶은 현재가. 하나라도 바뀌면 다시 그린다. */
export function useQuotes(codes: string[]): (code: string) => Quote | undefined {
  const key = codes.join();
  const version = useRef(0);
  const subscribe = useCallback((listener: () => void) => {
    const stops = key.split(",").filter(Boolean).map((code) => marketSocket.watchQuote(code, () => {
      version.current += 1;
      listener();
    }));
    return () => stops.forEach((stop) => stop());
  }, [key]);
  useSyncExternalStore(subscribe, () => version.current);
  return readQuote;
}
const readQuote = (code: string): Quote | undefined => marketSocket.quoteOf(code);

/** 이 화면이 떠 있는 동안 호가를 받는다. */
export function useOrderbookFeed(code: string | null, listener: (book: Orderbook) => void): void {
  useEffect(() => (code ? marketSocket.watchOrderbook(code, listener) : undefined), [code, listener]);
}
