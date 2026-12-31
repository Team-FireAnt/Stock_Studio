import { api } from "./api";
import { dayOf } from "./clock";
import { marketSocket, type TickMessage } from "./market-socket";
import type { TickRow, TicksAnswer } from "./types";

// 한 종목의 틱을 누적 거래량 순서로 모은다. 체결 목록, 틱 차트, 체결강도, 가격대별 거래량이 함께 쓴다(FE-TICK-08).

export const TICK_LIMIT = 20_000; // FE-TICK-11
const REPAIR_WAIT = 1200;
const FIRST_READ = 300;
const KEEP = 5_000;

export const cumOf = (row: TickRow): number => row[4];
export const sizeOf = (row: TickRow): number => row[3];

export type TapeChange =
  | { kind: "append"; rows: TickRow[] }
  | { kind: "insert" | "reset" | "older" };

/** 앞 틱과 이어지지 않는지. 사이의 틱이 빠진 것이다(5장). */
export function hasGap(previousCum: number, row: TickRow): boolean {
  return cumOf(row) - sizeOf(row) > previousCum;
}

/** 누적 거래량 순서로 끼워 넣는다. 이미 있는 것은 버린다. 새로 넣은 수를 돌려준다. */
export function insertTicks(rows: TickRow[], extra: TickRow[]): number {
  const have = new Set(rows.map(cumOf));
  const fresh = extra.filter((row) => !have.has(cumOf(row)));
  if (fresh.length === 0) return 0;
  rows.push(...fresh);
  rows.sort((a, b) => cumOf(a) - cumOf(b));
  return fresh.length;
}

export class Tape {
  readonly rows: TickRow[] = [];
  more = true;
  /** 첫 답을 받았는지. */
  ready = false;
  private readonly listeners = new Set<(change: TapeChange) => void>();
  private stop: (() => void)[] = [];
  private closing: ReturnType<typeof setTimeout> | null = null;
  /** 닫을 때마다 는다. 닫힌 뒤에 온 답을 버리는 데 쓴다. */
  private session = 0;
  private loadingOlder: Promise<void> | null = null;
  private repair: ReturnType<typeof setTimeout> | null = null;
  private readonly gaps: [from: number, to: number][] = [];

  readonly code: string;
  constructor(code: string) {
    this.code = code;
  }

  private open(): void {
    this.stop.push(marketSocket.watchTicks(this.code, (message) => this.receive(message)));
    // 차트가 이미 이 종목의 틱을 받고 있으면 서버가 첫 묶음(snapshot)을 다시 주지 않는다. 그래서 늘 한 번 물어본다.
    void this.loadOlder(FIRST_READ).catch(() => {});
  }

  private close(): void {
    this.closing = null;
    this.session += 1;
    this.loadingOlder = null;
    for (const stop of this.stop) stop();
    this.stop = [];
    if (this.repair) clearTimeout(this.repair);
    this.repair = null;
    this.rows.length = 0;
    this.gaps.length = 0;
    this.ready = false;
    this.more = true;
  }

  subscribe(listener: (change: TapeChange) => void): () => void {
    this.listeners.add(listener);
    if (this.closing) clearTimeout(this.closing);
    this.closing = null;
    if (this.stop.length === 0) this.open();
    return () => {
      this.listeners.delete(listener);
      // 탭을 바꾸거나 패널을 옮기면 곧바로 다시 연다. 그때마다 새로 받지 않게 잠깐 둔다.
      if (this.listeners.size === 0) this.closing = setTimeout(() => this.close(), KEEP);
    };
  }

  private tell(change: TapeChange): void {
    for (const listener of [...this.listeners]) listener(change);
  }

  private receive(message: TickMessage): void {
    if (message.kind === "snapshot") {
      const last = this.rows.at(-1);
      this.ready = true;
      const first = message.rows[0];
      if (last && first && dayOf(first[1]) === dayOf(last[1]) && !hasGap(cumOf(last), first) && cumOf(message.rows.at(-1)!) >= cumOf(last)) {
        this.append(message.rows.filter((row) => cumOf(row) > cumOf(last)));
        return;
      }
      // 이어지지 않는다. 날이 바뀌었거나 오래 끊겼다. 받은 것으로 새로 시작하고 앞은 물어본다.
      this.rows.splice(0, this.rows.length, ...message.rows);
      this.gaps.length = 0;
      this.more = true;
      this.tell({ kind: "reset" });
      return;
    }
    if (message.kind === "fill") {
      if (insertTicks(this.rows, message.rows)) this.tell({ kind: "insert" });
      return;
    }
    this.append(message.rows);
  }

  private append(rows: TickRow[]): void {
    const added: TickRow[] = [];
    for (const row of rows) {
      const last = this.rows.at(-1);
      if (last) {
        if (row[1] - last[1] > 3600 && dayOf(row[1]) !== dayOf(last[1])) {
          // 다음 날이 시작돼 누적 거래량을 0부터 다시 센다.
          this.rows.length = 0;
          this.gaps.length = 0;
          this.rows.push(row);
          this.tell({ kind: "reset" });
          continue;
        }
        if (cumOf(row) <= cumOf(last)) continue;
        if (hasGap(cumOf(last), row)) this.gaps.push([cumOf(last), cumOf(row) - sizeOf(row)]);
      }
      this.rows.push(row);
      added.push(row);
    }
    if (this.rows.length > TICK_LIMIT) this.rows.splice(0, this.rows.length - TICK_LIMIT);
    if (this.gaps.length && !this.repair) this.repair = setTimeout(() => void this.fillGaps(), REPAIR_WAIT);
    if (added.length) this.tell({ kind: "append", rows: added });
  }

  /** 빠진 구간의 틱을 다시 받아 메운다. 서버도 아직 못 받았으면 뒤에 `fill`로 온다. */
  private async fillGaps(): Promise<void> {
    const gaps = this.gaps.splice(0);
    this.repair = null;
    let inserted = 0;
    const { session } = this;
    for (const [from, to] of gaps) {
      try {
        const answer = await api.get<TicksAnswer>("/api/ticks", { code: this.code, from_cum: from, to_cum: to });
        if (this.session !== session) return;
        inserted += insertTicks(this.rows, answer.rows);
      } catch {
        // 못 메운 구간은 서버가 채운 뒤 fill로 보내 준다.
      }
    }
    if (inserted) this.tell({ kind: "insert" });
  }

  /** 앞쪽의 틱을 더 읽는다. */
  loadOlder(count = 600): Promise<void> {
    if (this.loadingOlder || !this.more || this.rows.length >= TICK_LIMIT) return this.loadingOlder ?? Promise.resolve();
    const before = this.rows[0] ? cumOf(this.rows[0]) : undefined;
    const { session } = this;
    const reading = api
      .get<TicksAnswer>("/api/ticks", { code: this.code, count, before_cum: before })
      .then((answer) => {
        if (this.session !== session) return;
        this.more = answer.more;
        const first = !this.ready;
        this.ready = true;
        if (insertTicks(this.rows, answer.rows) || first) this.tell({ kind: before === undefined ? "reset" : "older" });
      })
      .finally(() => {
        if (this.loadingOlder === reading) this.loadingOlder = null;
      });
    this.loadingOlder = reading;
    return reading;
  }
}

const tapes = new Map<string, Tape>();

export function tapeOf(code: string): Tape {
  let tape = tapes.get(code);
  if (!tape) {
    tape = new Tape(code);
    tapes.set(code, tape);
  }
  return tape;
}
