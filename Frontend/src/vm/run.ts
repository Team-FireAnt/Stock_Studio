import { BAR_COLUMNS, type Bars } from "@/lib/bars";
import { dayOf, dayStart, serverNow } from "@/lib/clock";
import type { ChartFeed, FeedChange } from "@/lib/feed";
import type {
  CheckResult, ChartMarker, CodeError, ConditionValue, Evaluated, HorizontalLine, RelationSpan, StrategyOrder,
} from "@/lib/types";
import type { EvaluateRequest, VmBars } from "./api";
import { batchVm, isCancelled, liveVm } from "./client";

// 차트에 보이는 구간만 VM으로 계산하고, 틱이 오면 마지막 봉만 다시 계산한다(FE-VM-02, FE-VM-04, FE-TICK-05).

export type FilledOrder = StrategyOrder & { filled_t: number; price: number };
/** 체결된 주문만 고른다. 사고판 점은 이것으로 찍는다. */
export const filledOf = (orders: StrategyOrder[]): FilledOrder[] => orders.filter((order): order is FilledOrder => order.filled_t !== null && order.price !== null);

/** VM이 낸 주문. `orders`를 주기 전의 VM이면 체결(`fills`)을 같은 모양으로 옮긴다. */
export function ordersOf(result: Evaluated, code = ""): StrategyOrder[] {
  if (result.orders) return result.orders;
  return (result.fills ?? []).map((fill) => ({
    code, side: fill.side, shares: fill.shares, reason: "strategy", order_type: "market", limit_price: null, expires_t: null,
    ordered_t: fill.t, signal_price: null, filled_t: fill.t, price: fill.price, fee: null, tax: null, unfilled: null, trade_no: null, conditions: [],
  }));
}

export interface RunPlot { name: string; color: string; panel: string; unit: string; values: Float64Array }
export interface RunOutput {
  /** plots의 첫 값이 가리키는 봉의 번호(Bars.base + i). */
  start: number;
  plots: RunPlot[];
  markers: ChartMarker[];
  hlines: HorizontalLine[];
  /** 이 코드가 낸 주문. 체결된 것은 `filled_t`가 있다. */
  orders: StrategyOrder[];
  conditions: ConditionValue[];
  position: Evaluated["position"];
  errors: CodeError[];
}

export interface RunInput {
  source: string;
  check: Pick<CheckResult, "warmup_bars" | "warmup_from_day_start" | "requirements">;
  feed: ChartFeed;
  leader: ChartFeed | null;
  /** 관계를 쓰는 코드에는 꼭 있어야 한다. null은 모름이다. */
  relations?: RelationSpan[] | null;
  /** 켜 둔 매매 전략의 기록. 받지 못했으면 null(FE-RUN-05). */
  orders?: StrategyOrder[] | null;
}

export function packBars(bars: Bars, code: string, interval: string, from: number, to: number): VmBars {
  return { code, interval, columns: BAR_COLUMNS, rows: bars.rows(from, to) };
}

/** 앞쪽에 넣을 첫 봉의 자리. 하루마다 새로 시작하는 값을 쓰면 그날의 첫 봉부터 넣는다(FE-VM-13). */
export function warmupStart(bars: Bars, from: number, check: Pick<CheckResult, "warmup_bars" | "warmup_from_day_start">): number {
  let start = Math.max(0, from - check.warmup_bars);
  if (check.warmup_from_day_start && start < bars.length) {
    start = Math.min(start, bars.lowerBound(dayStart(dayOf(bars.t[start])) + 1));
  }
  return start;
}

/** 기준 종목의 봉도 같은 수만큼 더 넣는다. */
export function leaderSlice(leader: Bars, fromTime: number, toTime: number, warmup: number): [from: number, to: number] {
  const to = leader.lowerBound(toTime + 1);
  return [Math.max(0, leader.lowerBound(fromTime) - warmup), to];
}

export class ChartRun {
  output: RunOutput | null = null;
  problem: string | null = null;
  private readonly input: RunInput;
  private readonly changed: () => void;
  private readonly stops: (() => void)[] = [];
  private view: [from: number, to: number] | null = null; // 봉의 번호(절대)
  private session: { id: number; life: number; next: number } | null = null;
  private buffers: Float64Array[] = [];
  private count = 0;
  private fixedMarkers: ChartMarker[] = [];
  private fixedOrders: StrategyOrder[] = [];
  private controller: AbortController | null = null;
  private busy = false;
  private again = false;
  private recompute: ReturnType<typeof setTimeout> | null = null;
  private dead = false;
  private warmupShort = false;
  /** 앞에 준비용 봉을 다 넣고 계산한 첫 봉의 번호. 이보다 왼쪽이 보이면 다시 계산한다. */
  private solid = 0;

  constructor(input: RunInput, changed: () => void) {
    this.input = input;
    this.changed = changed;
    this.stops.push(input.feed.subscribe((change) => this.barsChanged(change)));
    if (input.leader) this.stops.push(input.leader.subscribe((change) => this.leaderChanged(change)));
  }

  destroy(): void {
    this.dead = true;
    for (const stop of this.stops) stop();
    if (this.recompute) clearTimeout(this.recompute);
    this.controller?.abort();
    this.closeSession();
  }

  private closeSession(): void {
    if (this.session && this.session.life === liveVm.life) void liveVm.call("close", [this.session.id]).catch(() => {});
    this.session = null;
  }

  /** 화면에 보이는 봉의 자리. 이미 계산한 구간 안이면 아무것도 하지 않는다. */
  show(from: number, to: number): void {
    const { bars } = this.input.feed;
    this.view = [bars.base + from, bars.base + to];
    if (!this.covers()) this.plan(0);
  }

  private covers(): boolean {
    if (!this.output || !this.view) return false;
    const { bars } = this.input.feed;
    const end = bars.base + bars.length;
    const from = Math.max(this.view[0], bars.base);
    const to = Math.min(this.view[1], end);
    const computed = this.output.start + this.count;
    if (from < this.solid) return false;
    return to <= computed || (this.session !== null && computed >= end - 1);
  }

  private plan(wait: number): void {
    if (this.recompute) {
      if (wait > 0) return;
      clearTimeout(this.recompute);
    }
    this.recompute = setTimeout(() => {
      this.recompute = null;
      void this.compute();
    }, wait);
  }

  private leaderChanged(change: FeedChange): void {
    if (change === "last") return; // 기준 종목의 만들어지는 봉은 다음 계산에서 함께 넣는다
    this.plan(change === "reset" || change === "older" ? 0 : 250);
  }

  private barsChanged(change: FeedChange): void {
    if (change === "reset") {
      this.controller?.abort();
      this.closeSession();
      this.output = null;
      this.plan(0);
      return;
    }
    if (change === "older") {
      if (this.warmupShort || !this.covers()) this.plan(0);
      return;
    }
    if (change === "correct") {
      if (this.output) this.plan(120);
      return;
    }
    if (!this.session) return;
    // 기준 종목의 같은 봉이 아직 안 왔을 수 있다. 이어 붙이지 않고 새로 계산해야 값이 어긋나지 않는다.
    if (change === "append" && this.input.leader) return this.plan(300);
    void this.advance();
  }

  private request(from: number, to: number): EvaluateRequest {
    const { feed, leader, source, relations, orders, check } = this.input;
    const { bars } = feed;
    const packed = [packBars(bars, feed.code, feed.interval, from, to)];
    if (leader && to > from) {
      const [start, end] = leaderSlice(leader.bars, bars.t[from], bars.t[to - 1], check.warmup_bars);
      packed.push(packBars(leader.bars, leader.code, leader.interval, start, end));
    }
    return { source, code: feed.code, bars: packed, relations: relations ?? null, position: null, orders: orders ?? null };
  }

  private async compute(): Promise<void> {
    const { feed, leader, check } = this.input;
    const { bars } = feed;
    if (this.dead || !this.view || bars.length === 0) return;
    if (leader && leader.bars.length === 0) return; // 기준 종목의 봉이 오면 다시 불린다
    this.controller?.abort();
    const controller = new AbortController();
    this.controller = controller;

    const from = Math.max(0, this.view[0] - bars.base);
    const to = Math.min(bars.length, this.view[1] - bars.base);
    const pad = Math.max(240, to - from);
    const first = Math.max(0, from - pad);
    let last = Math.min(bars.length, to + pad);
    if (bars.length - last < 300) last = bars.length;
    const start = warmupStart(bars, first, check);
    this.warmupShort = feed.more && first - start < check.warmup_bars;
    if (this.warmupShort && from < check.warmup_bars) {
      // 앞쪽에 넣을 봉이 모자라면 옛 봉을 더 읽는다(FE-CHART-17). 그동안은 있는 만큼으로 그린다.
      void feed.loadOlder(Math.min(5000, Math.max(600, check.warmup_bars - from + pad)));
    }
    const live = last === bars.length;
    const base = bars.base;
    // 더 읽을 봉이 없으면 맨 앞은 준비용 봉 없이 계산한 것이 가장 나은 값이다.
    const solid = base + (first - start >= check.warmup_bars ? first : this.warmupShort ? start + check.warmup_bars : start);
    try {
      if (!live) {
        this.closeSession();
        const result = await batchVm.call("evaluate", [this.request(start, last)], controller.signal);
        if (!controller.signal.aborted) this.adopt(result, base + start, last - start, solid);
        return;
      }
      // 끝난 봉까지만 계산해 두고, 만들어지는 봉은 peek으로 구한다.
      const forming = bars.t[bars.length - 1] > serverNow();
      const finished = forming ? bars.length - 1 : bars.length;
      if (finished <= start) return;
      const request = this.request(start, finished);
      const { session, result } = await liveVm.call("open", [request], controller.signal);
      if (controller.signal.aborted || this.dead) {
        void liveVm.call("close", [session]).catch(() => {});
        return;
      }
      this.closeSession();
      this.session = { id: session, life: liveVm.life, next: base + finished };
      this.adopt(result, base + start, finished - start, solid);
      void this.advance();
    } catch (error) {
      if (isCancelled(error) || controller.signal.aborted) return;
      this.problem = error instanceof Error ? error.message : String(error);
      this.changed();
    }
  }

  private adopt(result: Evaluated, start: number, count: number, solid: number): void {
    this.solid = solid;
    this.problem = result.ok ? null : result.errors[0]?.message ?? "코드를 계산하지 못했어요.";
    this.count = count;
    this.buffers = result.plots.map((plot) => {
      const buffer = new Float64Array(count + 256).fill(NaN);
      buffer.set(plot.values.subarray(0, count));
      return buffer;
    });
    this.fixedMarkers = result.markers;
    this.fixedOrders = ordersOf(result);
    this.output = {
      start,
      plots: result.plots.map((plot, index) => ({
        name: plot.name, color: plot.color, panel: plot.panel, unit: plot.unit, values: this.buffers[index].subarray(0, count),
      })),
      markers: result.markers, hlines: result.hlines, orders: this.fixedOrders,
      conditions: result.conditions, position: result.position, errors: result.errors,
    };
    this.changed();
  }

  /** 새로 끝난 봉을 이어 넣고, 만들어지는 봉의 값을 구한다. 앞의 것이 끝나기 전에 또 불리면 한 번만 더 한다. */
  private async advance(): Promise<void> {
    if (this.busy) {
      this.again = true;
      return;
    }
    this.busy = true;
    try {
      do {
        this.again = false;
        await this.step();
      } while (this.again && !this.dead);
    } catch (error) {
      if (!isCancelled(error)) {
        this.session = null;
        this.plan(500);
      }
    } finally {
      this.busy = false;
    }
  }

  private async step(): Promise<void> {
    const session = this.session;
    const { feed } = this.input;
    const { bars } = feed;
    if (!session || this.dead || bars.length === 0) return;
    if (session.life !== liveVm.life) {
      this.session = null;
      this.plan(0);
      return;
    }
    const end = bars.base + bars.length;
    const forming = bars.t[bars.length - 1] > serverNow() && feed.interval !== "tick";
    const finished = forming ? end - 1 : end;
    if (session.next < bars.base) return; // 봉이 통째로 바뀌었다. 새로 계산하는 중이다
    if (finished > session.next) {
      const from = session.next;
      const result = await liveVm.call("push", [session.id, this.request(from - bars.base, finished - bars.base).bars]);
      if (this.session !== session) return;
      session.next = finished;
      this.write(result, from);
      this.fixedMarkers = [...this.fixedMarkers, ...result.markers];
      this.fixedOrders = [...this.fixedOrders, ...ordersOf(result)];
      this.publish(result, [], []);
    }
    if (forming && this.session === session) {
      const place = end - 1;
      const result = await liveVm.call("peek", [session.id, this.request(place - bars.base, end - bars.base).bars]);
      if (this.session !== session) return;
      this.write(result, place);
      this.publish(result, result.markers, ordersOf(result));
    }
  }

  private write(result: Evaluated, from: number): void {
    const output = this.output;
    if (!output) return;
    const at = from - output.start;
    result.plots.forEach((plot, index) => {
      let buffer = this.buffers[index];
      if (!buffer || at < 0) return;
      const need = at + plot.values.length;
      if (need > buffer.length) {
        const larger = new Float64Array(need + 512).fill(NaN);
        larger.set(buffer);
        this.buffers[index] = buffer = larger;
      }
      buffer.set(plot.values, at);
      this.count = Math.max(this.count, need);
    });
  }

  private publish(result: Evaluated, liveMarkers: ChartMarker[], liveOrders: StrategyOrder[]): void {
    const output = this.output;
    if (!output) return;
    this.output = {
      ...output,
      plots: output.plots.map((plot, index) => ({ ...plot, values: (this.buffers[index] ?? plot.values).subarray(0, this.count) })),
      markers: liveMarkers.length ? [...this.fixedMarkers, ...liveMarkers] : this.fixedMarkers,
      orders: liveOrders.length ? [...this.fixedOrders, ...liveOrders] : this.fixedOrders,
      conditions: result.conditions,
      position: result.position,
    };
    this.changed();
  }
}
