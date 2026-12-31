import { periodKey } from "./intervals";
import type { BarRow, ChartInterval, Interval, Session } from "./types";

const SESSION_CODES: Record<Session, number> = { pre: 1, regular: 2, after: 3 };
const SESSION_NAMES: (Session | null)[] = [null, "pre", "regular", "after"];

export const BAR_COLUMNS = ["t", "open", "high", "low", "close", "volume", "value", "session", "prev_close"];

/**
 * 봉을 칸마다 숫자 배열로 담는다. 차트가 한 프레임에 수만 개를 훑어도 느리지 않게 하려는 것이다.
 * `base`는 맨 앞 봉의 번호다. 앞에 옛 봉을 붙이면 줄어들고, 이미 있던 봉의 번호(base + i)는 그대로다.
 */
export class Bars {
  length = 0;
  base = 0;
  t = new Float64Array(0);
  open = new Float64Array(0);
  high = new Float64Array(0);
  low = new Float64Array(0);
  close = new Float64Array(0);
  volume = new Float64Array(0);
  value = new Float64Array(0);
  prevClose = new Float64Array(0);
  session = new Uint8Array(0);

  static from(rows: BarRow[]): Bars {
    const bars = new Bars();
    bars.reserve(rows.length);
    for (const row of rows) bars.append(row);
    return bars;
  }

  private reserve(size: number): void {
    if (size <= this.t.length) return;
    const capacity = Math.max(size, Math.ceil(this.t.length * 1.5), 64);
    const grow = (old: Float64Array) => {
      const next = new Float64Array(capacity);
      next.set(old.subarray(0, this.length));
      return next;
    };
    this.t = grow(this.t);
    this.open = grow(this.open);
    this.high = grow(this.high);
    this.low = grow(this.low);
    this.close = grow(this.close);
    this.volume = grow(this.volume);
    this.value = grow(this.value);
    this.prevClose = grow(this.prevClose);
    const session = new Uint8Array(capacity);
    session.set(this.session.subarray(0, this.length));
    this.session = session;
  }

  set(index: number, row: BarRow): void {
    this.t[index] = row[0];
    this.open[index] = row[1];
    this.high[index] = row[2];
    this.low[index] = row[3];
    this.close[index] = row[4];
    this.volume[index] = row[5];
    this.value[index] = row[6];
    this.session[index] = row[7] ? SESSION_CODES[row[7]] : 0;
    this.prevClose[index] = row[8] ?? NaN;
  }

  append(row: BarRow): void {
    this.reserve(this.length + 1);
    this.set(this.length, row);
    this.length += 1;
  }

  prepend(rows: BarRow[]): void {
    if (rows.length === 0) return;
    const count = rows.length;
    const old = this.length;
    this.reserve(old + count);
    for (const column of [this.t, this.open, this.high, this.low, this.close, this.volume, this.value, this.prevClose, this.session]) {
      column.copyWithin(count, 0, old);
    }
    rows.forEach((row, index) => this.set(index, row));
    this.length += count;
    this.base -= count;
  }

  /** 앞쪽 `count`개를 버린다. 틱 차트의 한도에 쓴다. */
  dropFirst(count: number): void {
    if (count <= 0) return;
    for (const column of [this.t, this.open, this.high, this.low, this.close, this.volume, this.value, this.prevClose, this.session]) {
      column.copyWithin(0, count, this.length);
    }
    this.length -= count;
    this.base += count;
  }

  row(index: number): BarRow {
    const previous = this.prevClose[index];
    return [
      this.t[index], this.open[index], this.high[index], this.low[index], this.close[index],
      this.volume[index], this.value[index], SESSION_NAMES[this.session[index]], Number.isNaN(previous) ? null : previous,
    ];
  }

  rows(from = 0, to = this.length): BarRow[] {
    const rows: BarRow[] = [];
    for (let index = Math.max(0, from); index < Math.min(this.length, to); index += 1) rows.push(this.row(index));
    return rows;
  }

  sessionAt(index: number): Session | null {
    return SESSION_NAMES[this.session[index]];
  }

  /** `t`보다 작지 않은 첫 봉의 자리. 없으면 length. */
  lowerBound(t: number): number {
    let low = 0;
    let high = this.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (this.t[middle] < t) low = middle + 1;
      else high = middle;
    }
    return low;
  }

  /** 끝난 시각이 `t`인 봉의 자리. 없으면 -1. */
  indexOf(t: number): number {
    const index = this.lowerBound(t);
    return index < this.length && this.t[index] === t ? index : -1;
  }

  get lastTime(): number | null {
    return this.length ? this.t[this.length - 1] : null;
  }
}

export type MergeResult = { from: number; appended: number; changed: number };

/**
 * 서버가 준 봉을 끼워 넣는다. 같은 봉이면 바꾸고 뒤의 봉이면 붙인다.
 * 이미 가진 것보다 앞의 봉은 `prepend`가 맡으므로 여기서는 버린다.
 */
export function mergeBars(bars: Bars, rows: BarRow[], interval: ChartInterval): MergeResult {
  const result: MergeResult = { from: bars.length, appended: 0, changed: 0 };
  const keyOf = (t: number) => (interval === "tick" ? t : periodKey(interval as Interval, t));
  for (const row of rows) {
    if (bars.length === 0 || row[0] > bars.t[bars.length - 1]) {
      const last = bars.length - 1;
      if (last >= 0 && keyOf(bars.t[last]) === keyOf(row[0])) {
        bars.set(last, row);
        result.changed += 1;
        result.from = Math.min(result.from, last);
        continue;
      }
      bars.append(row);
      result.appended += 1;
      result.from = Math.min(result.from, bars.length - 1);
      continue;
    }
    let index = bars.indexOf(row[0]);
    if (index < 0) {
      const near = bars.lowerBound(row[0]);
      if (near < bars.length && keyOf(bars.t[near]) === keyOf(row[0])) index = near;
    }
    if (index < 0) continue;
    if (sameRow(bars, index, row)) continue;
    bars.set(index, row);
    result.changed += 1;
    result.from = Math.min(result.from, index);
  }
  return result;
}

function sameRow(bars: Bars, index: number, row: BarRow): boolean {
  return bars.t[index] === row[0] && bars.open[index] === row[1] && bars.high[index] === row[2] && bars.low[index] === row[3]
    && bars.close[index] === row[4] && bars.volume[index] === row[5] && bars.value[index] === row[6];
}
