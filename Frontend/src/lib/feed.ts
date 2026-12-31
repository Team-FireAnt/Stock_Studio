import { api } from "./api";
import { Bars, mergeBars } from "./bars";
import { dayOf, kstParts, marketState, serverNow } from "./clock";
import { barEnd, minutesOf, periodKey } from "./intervals";
import { marketSocket, type TickMessage } from "./market-socket";
import { cumOf, hasGap, sizeOf, tapeOf, TICK_LIMIT, type TapeChange } from "./tape";
import type { BarRow, BarsAnswer, ChartInterval, Interval, Session, TickRow } from "./types";

// 차트 하나의 봉. 끝난 봉은 서버에서 받고, 만들어지는 봉 하나만 틱으로 만든다(FE-TICK-01~07).

export type FeedChange =
  | "reset" // 봉이 통째로 바뀌었다
  | "older" // 앞에 옛 봉을 붙였다
  | "append" // 뒤에 새 봉이 붙었다
  | "last" // 마지막 봉의 값만 바뀌었다
  | "correct"; // 이미 있던 봉이 서버의 것으로 고쳐졌다

export type FeedStatus = "loading" | "ready" | "error";

export interface ChartFeed {
  readonly code: string;
  readonly interval: ChartInterval;
  readonly bars: Bars;
  readonly status: FeedStatus;
  readonly error: unknown;
  readonly more: boolean;
  readonly loadingOlder: boolean;
  subscribe(listener: (change: FeedChange) => void): () => void;
  loadOlder(count?: number): Promise<void>;
  reload(): Promise<void>;
}

export const PAGE = 600; // FE-CHART-13
const CONFIRM_WAIT = 2500; // 서버는 1분이 끝나고 2초 뒤에 봉을 확정한다
const RECENT_LIMIT = 4000;
const FAR = 800 * 86_400;

export const isIndexCode = (code: string): boolean => code === "KOSPI" || code === "KOSDAQ";

export function sessionOf(t: number): Session {
  const { hour, minute } = kstParts(t);
  const minutes = hour * 60 + minute;
  if (minutes < 9 * 60) return "pre";
  return minutes < 15 * 60 + 40 ? "regular" : "after";
}

abstract class FeedBase {
  bars = new Bars();
  status: FeedStatus = "loading";
  error: unknown = null;
  more = true;
  protected readonly listeners = new Set<(change: FeedChange) => void>();
  protected tell(change: FeedChange): void {
    for (const listener of [...this.listeners]) listener(change);
  }
}

export class BarFeed extends FeedBase implements ChartFeed {
  readonly code: string;
  readonly interval: Interval;
  readonly extended: boolean;
  private stops: (() => void)[] = [];
  private running = false;
  private generation = 0;
  /** 봉이 `cumDay`의 누적 거래량 얼마까지 반영했는지. */
  private cum = 0;
  private cumDay = "";
  /** 봉을 읽는 동안 온 틱을 모아 두고, 다시 읽은 봉 위에 다시 더한다. */
  private recent: TickRow[] = [];
  private confirm: ReturnType<typeof setTimeout> | null = null;
  private repair: ReturnType<typeof setTimeout> | null = null;
  private older: Promise<void> | null = null;

  constructor(code: string, interval: Interval, extended: boolean) {
    super();
    this.code = code;
    this.interval = interval;
    this.extended = extended;
  }

  get loadingOlder(): boolean {
    return this.older !== null;
  }

  subscribe(listener: (change: FeedChange) => void): () => void {
    this.listeners.add(listener);
    if (this.listeners.size === 1) this.start();
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size === 0) this.stop();
    };
  }

  private params(): Record<string, string | number | undefined> {
    return {
      code: this.code,
      interval: this.interval,
      extended: !this.extended && minutesOf(this.interval) !== null ? 0 : undefined,
    };
  }

  private start(): void {
    this.running = true;
    if (isIndexCode(this.code)) {
      this.stops.push(marketSocket.indices.subscribe(() => this.receiveIndex()));
    } else {
      this.stops.push(marketSocket.watchTicks(this.code, (message) => this.receive(message)));
      if (this.interval === "1m") {
        this.stops.push(marketSocket.onMinuteBars(this.code, ({ rows, cum }) => this.confirmMinute(rows, cum)));
      }
    }
    this.stops.push(marketSocket.onReconnect(() => void this.refreshTail()));
    let day = marketState.get()?.day;
    this.stops.push(marketState.subscribe(() => {
      const now = marketState.get()?.day;
      if (day && now && now !== day) void this.reload();
      day = now;
    }));
    if (this.bars.length === 0 || this.status === "error") void this.reload();
    else void this.refreshTail();
    this.planConfirm();
  }

  private stop(): void {
    this.running = false;
    for (const stop of this.stops) stop();
    this.stops = [];
    this.recent = [];
    if (this.confirm) clearTimeout(this.confirm);
    if (this.repair) clearTimeout(this.repair);
    this.confirm = this.repair = null;
  }

  async reload(): Promise<void> {
    const generation = ++this.generation;
    if (this.bars.length === 0) this.status = "loading";
    try {
      const answer = await api.get<BarsAnswer>("/api/bars", { ...this.params(), count: PAGE });
      if (generation !== this.generation) return;
      this.bars = Bars.from(answer.rows);
      this.more = answer.more;
      this.status = "ready";
      this.error = null;
      this.replay(answer.cum_volume);
      this.tell("reset");
    } catch (error) {
      if (generation !== this.generation) return;
      this.error = error;
      this.status = this.bars.length ? "ready" : "error";
      this.tell("reset");
    }
  }

  /** 서버의 봉이 오늘의 누적 거래량 어디까지 반영했는지로 되돌린 뒤, 그 뒤의 틱만 다시 더한다. */
  private replay(cum: number | null): void {
    this.cum = cum ?? 0;
    this.cumDay = marketState.get()?.day ?? dayOf(serverNow());
    this.recent = this.recent.filter((row) => dayOf(row[1]) >= this.cumDay);
    for (const row of this.recent) if (cumOf(row) > this.cum) this.apply(row);
  }

  private async refreshTail(): Promise<void> {
    if (this.bars.length === 0) return this.reload();
    const generation = this.generation;
    const from = this.bars.t[Math.max(0, this.bars.length - 3)];
    try {
      const answer = await api.get<BarsAnswer>("/api/bars", { ...this.params(), from, to: Math.ceil(serverNow()) + FAR });
      if (generation !== this.generation || !this.running) return;
      const last = answer.rows.at(-1);
      const mine = this.bars.lastTime;
      if (answer.more || (last && mine !== null && last[0] < mine - 86_400 * 2)) return void this.reload();
      const before = this.bars.length;
      const merged = mergeBars(this.bars, answer.rows, this.interval);
      this.replay(answer.cum_volume);
      if (this.bars.length > before) this.tell("append");
      if (merged.changed) this.tell("correct");
    } catch {
      // 다시 이어질 때나 다음 봉이 끝날 때 또 읽는다.
    }
  }

  private planConfirm(): void {
    if (this.confirm) clearTimeout(this.confirm);
    const minutes = minutesOf(this.interval);
    if (minutes === null) return;
    const now = serverNow();
    const wait = (barEnd(this.interval, now) - now) * 1000 + CONFIRM_WAIT;
    this.confirm = setTimeout(() => {
      const state = marketState.get();
      const open = state === null || state.session !== "closed";
      // 1분봉은 서버가 확정한 봉을 밀어 준다. 나머지는 물어본다.
      if (open && (this.interval !== "1m" || isIndexCode(this.code))) void this.refreshTail();
      this.planConfirm();
    }, wait);
  }

  private confirmMinute(rows: BarRow[], cum: number | null): void {
    if (this.status !== "ready") return;
    const wanted = this.extended ? rows : rows.filter((row) => row[7] === "regular");
    const before = this.bars.length;
    const merged = mergeBars(this.bars, wanted, this.interval);
    if (cum !== null && cum > this.cum) this.cum = cum;
    if (this.bars.length > before) this.tell("append");
    if (merged.changed) this.tell("correct");
  }

  private receive(message: TickMessage): void {
    if (message.kind === "fill") {
      const minutes = minutesOf(this.interval);
      if (minutes !== 1) this.planRepair(1000);
      return;
    }
    this.recent.push(...message.rows);
    if (this.recent.length > RECENT_LIMIT) this.recent.splice(0, this.recent.length - RECENT_LIMIT);
    if (this.status !== "ready") return;
    const before = this.bars.length;
    let changed = false;
    for (const row of message.rows) changed = this.apply(row) || changed;
    if (this.bars.length > before) this.tell("append");
    else if (changed) this.tell("last");
  }

  /** 틱 하나를 만들어지는 봉에 더한다. 바뀌었으면 true. */
  private apply(row: TickRow): boolean {
    const t = row[1];
    const price = row[2];
    const cum = cumOf(row);
    const day = dayOf(t);
    if (day < this.cumDay) return false; // 어제 체결이다. 누적 거래량이 더 커서, 더하면 오늘 체결이 모두 이미 더한 것이 된다
    if (day > this.cumDay) {
      this.cum = 0;
      this.cumDay = day;
    }
    if (cum <= this.cum) return false;
    if (this.cum > 0 && hasGap(this.cum, row)) this.planRepair((barEnd("1m", t) - serverNow()) * 1000 + CONFIRM_WAIT);
    const added = Math.min(sizeOf(row), cum - this.cum);
    this.cum = cum;
    const session = sessionOf(t);
    if (!this.extended && session !== "regular" && minutesOf(this.interval) !== null) return false;

    const bars = this.bars;
    const last = bars.length - 1;
    const end = barEnd(this.interval, t);
    if (last >= 0) {
      const same = periodKey(this.interval, bars.t[last]) === periodKey(this.interval, end);
      if (same) {
        bars.high[last] = Math.max(bars.high[last], price);
        bars.low[last] = Math.min(bars.low[last], price);
        bars.close[last] = price;
        bars.volume[last] += added;
        bars.value[last] += added * price;
        return true;
      }
      if (end < bars.t[last]) return false; // 이미 끝난 봉의 것이다. 서버가 고쳐 준다
    }
    const newDay = last < 0 || dayOf(bars.t[last]) !== day;
    const previous = last < 0 ? null : newDay ? bars.close[last] : numberOrNull(bars.prevClose[last]);
    bars.append([end, price, price, price, price, added, added * price, session, previous]);
    return true;
  }

  private planRepair(wait: number): void {
    if (this.repair) return;
    this.repair = setTimeout(() => {
      this.repair = null;
      void this.refreshTail();
    }, Math.max(200, wait));
  }

  private receiveIndex(): void {
    if (this.status !== "ready") return;
    const index = marketSocket.indices.get().find((item) => item.name === this.code);
    if (!index || index.value === null || index.t === null) return;
    const bars = this.bars;
    const last = bars.length - 1;
    const end = barEnd(this.interval, index.t);
    if (last >= 0 && periodKey(this.interval, bars.t[last]) === periodKey(this.interval, end)) {
      if (bars.close[last] === index.value) return;
      bars.high[last] = Math.max(bars.high[last], index.value);
      bars.low[last] = Math.min(bars.low[last], index.value);
      bars.close[last] = index.value;
      this.tell("last");
      return;
    }
    if (last >= 0 && end < bars.t[last]) return;
    if (sessionOf(index.t) !== "regular") return;
    const newDay = last < 0 || dayOf(bars.t[last]) !== dayOf(index.t);
    bars.append([end, index.value, index.value, index.value, index.value, 0, 0, "regular", last < 0 ? null : newDay ? bars.close[last] : numberOrNull(bars.prevClose[last])]);
    this.tell("append");
  }

  loadOlder(count = PAGE): Promise<void> {
    if (this.older || !this.more || this.bars.length === 0) return this.older ?? Promise.resolve();
    const generation = this.generation;
    let added = false;
    this.older = api
      .get<BarsAnswer>("/api/bars", { ...this.params(), count, before: this.bars.t[0] })
      .then((answer) => {
        if (generation !== this.generation) return;
        this.more = answer.more && answer.rows.length > 0;
        const first = this.bars.t[0];
        const before = this.bars.length;
        this.bars.prepend(answer.rows.filter((row) => row[0] < first));
        added = this.bars.length > before || !this.more;
      })
      .catch(() => {
        // 다음에 왼쪽 끝에 닿으면 다시 읽는다. 실패를 "옛 봉이 붙었다"로 알리면 끝없이 다시 묻게 된다.
      })
      .finally(() => {
        this.older = null;
        this.tell(added ? "older" : "last");
      });
    this.tell("last"); // 불러오는 중임을 보이게 한다
    return this.older;
  }
}

const numberOrNull = (value: number): number | null => (Number.isNaN(value) ? null : value);

/** 틱 하나가 봉 하나인 봉(FE-CHART-11). */
export class TickFeed extends FeedBase implements ChartFeed {
  readonly interval = "tick" as const;
  readonly code: string;
  private stopTape: (() => void) | null = null;
  private older: Promise<void> | null = null;

  constructor(code: string) {
    super();
    this.code = code;
  }

  get loadingOlder(): boolean {
    return this.older !== null;
  }

  subscribe(listener: (change: FeedChange) => void): () => void {
    this.listeners.add(listener);
    if (this.listeners.size === 1) {
      const tape = tapeOf(this.code);
      this.stopTape = tape.subscribe((change) => this.receive(change));
      if (tape.ready) this.rebuild("reset");
      void this.reload();
    }
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size > 0) return;
      this.stopTape?.();
      this.stopTape = null;
    };
  }

  private rebuild(change: FeedChange): void {
    const tape = tapeOf(this.code);
    const end = this.bars.base + this.bars.length;
    this.bars = Bars.from(tape.rows.map(tickRow));
    if (change === "older") this.bars.base = end - this.bars.length;
    this.more = tape.more && this.bars.length < TICK_LIMIT;
    if (tape.ready) this.status = "ready";
    this.tell(change);
  }

  private receive(change: TapeChange): void {
    if (change.kind !== "append") {
      this.rebuild(change.kind === "older" ? "older" : "reset");
      return;
    }
    for (const row of change.rows) this.bars.append(tickRow(row));
    if (this.bars.length > TICK_LIMIT) this.bars.dropFirst(this.bars.length - TICK_LIMIT);
    this.status = "ready";
    this.tell("append");
  }

  async reload(): Promise<void> {
    const tape = tapeOf(this.code);
    try {
      if (tape.rows.length < PAGE) await tape.loadOlder(PAGE);
      this.error = null;
      if (this.status !== "ready") this.rebuild("reset");
    } catch (error) {
      this.error = error;
      this.status = this.bars.length ? "ready" : "error";
      this.tell("reset");
    }
  }

  loadOlder(count = PAGE): Promise<void> {
    if (this.older || !this.more) return this.older ?? Promise.resolve();
    this.older = tapeOf(this.code)
      .loadOlder(count)
      .catch(() => {})
      .finally(() => {
        this.older = null;
        this.more = tapeOf(this.code).more && this.bars.length < TICK_LIMIT;
        this.tell("last");
      });
    this.tell("last"); // 불러오는 중임을 보이게 한다
    return this.older;
  }
}

function tickRow(row: TickRow): BarRow {
  return [row[1], row[2], row[2], row[2], row[2], sizeOf(row), sizeOf(row) * row[2], sessionOf(row[1]), null];
}

/** 정해진 기간의 봉. 백테스트와 디버거가 쓴다. 다 읽은 뒤에는 바뀌지 않는다. */
export class RangeFeed extends FeedBase implements ChartFeed {
  readonly code: string;
  readonly interval: Interval;
  readonly from: number;
  readonly to: number;
  progress = 0;
  private controller: AbortController | null = null;
  readonly loadingOlder = false;

  constructor(code: string, interval: Interval, from: number, to: number) {
    super();
    this.code = code;
    this.interval = interval;
    this.from = from;
    this.to = to;
    this.more = false;
  }

  subscribe(listener: (change: FeedChange) => void): () => void {
    this.listeners.add(listener);
    if (this.bars.length === 0 && !this.controller) void this.reload();
    return () => {
      this.listeners.delete(listener);
      if (this.listeners.size === 0) {
        this.controller?.abort();
        this.controller = null;
      }
    };
  }

  async reload(): Promise<void> {
    this.controller?.abort();
    const controller = new AbortController();
    this.controller = controller;
    this.status = "loading";
    this.progress = 0;
    // 한 번에 20,000개까지 온다. 뒤에서부터 받아 앞에 붙인다.
    const pages: BarRow[][] = [];
    let to = this.to;
    try {
      for (;;) {
        const answer = await api.get<BarsAnswer>("/api/bars", { code: this.code, interval: this.interval, from: this.from, to }, controller.signal);
        if (controller.signal.aborted) return;
        pages.unshift(answer.rows);
        const first = answer.rows[0];
        if (!answer.more || !first) break;
        to = first[0] - 1;
        this.progress = (this.to - to) / Math.max(1, this.to - this.from);
        this.tell("last");
      }
      this.bars = Bars.from(pages.flat());
      this.status = "ready";
      this.error = null;
      this.progress = 1;
    } catch (error) {
      if (controller.signal.aborted) return;
      this.error = error;
      this.status = "error";
    }
    if (this.controller === controller) this.controller = null;
    this.tell("reset");
  }

  loadOlder(): Promise<void> {
    return Promise.resolve();
  }
}

const feeds = new Map<string, ChartFeed>();
const FEED_LIMIT = 40;

/** 같은 종목과 봉 길이를 보는 차트끼리 봉을 함께 쓴다. */
export function feedOf(code: string, interval: ChartInterval, extended = true): ChartFeed {
  const key = `${code}|${interval}|${extended ? 1 : 0}`;
  let feed = feeds.get(key);
  if (feed) {
    feeds.delete(key);
    feeds.set(key, feed);
    return feed;
  }
  feed = interval === "tick" ? new TickFeed(code) : new BarFeed(code, interval, extended);
  feeds.set(key, feed);
  if (feeds.size > FEED_LIMIT) feeds.delete(feeds.keys().next().value as string);
  return feed;
}

export function rangeFeed(code: string, interval: Interval, from: number, to: number): RangeFeed {
  const key = `range|${code}|${interval}|${from}|${to}`;
  const known = feeds.get(key);
  if (known) return known as RangeFeed;
  const feed = new RangeFeed(code, interval, from, to);
  feeds.set(key, feed);
  if (feeds.size > FEED_LIMIT) feeds.delete(feeds.keys().next().value as string);
  return feed;
}
