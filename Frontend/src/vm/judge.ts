import type { ChartFeed } from "@/lib/feed";
import type { CheckResult, Evaluated, RelationSpan } from "@/lib/types";
import type { EvaluateRequest, VmBars } from "./api";
import { batchVm, liveVm, type VmClient } from "./client";
import { leaderSlice, packBars, warmupStart } from "./run";

// 디버거가 멈춘 봉 하나의 조건 값을 구한다. 체결은 흉내 내지 않고 저장된 보유를 넣는다(FE-VM-12).

export interface JudgeInput {
  source: string;
  check: Pick<CheckResult, "warmup_bars" | "warmup_from_day_start">;
  feed: ChartFeed;
  leader: ChartFeed | null;
  relations: RelationSpan[] | null;
}
export type JudgePosition = { shares: number; average: number } | null;

export class Judge {
  private readonly input: JudgeInput;
  private readonly live: Pick<VmClient, "call" | "life">;
  private readonly batch: Pick<VmClient, "call">;
  private session: { id: number; life: number; next: number; holding: string } | null = null;

  constructor(input: JudgeInput, clients: { live: Pick<VmClient, "call" | "life">; batch: Pick<VmClient, "call"> } = { live: liveVm, batch: batchVm }) {
    this.input = input;
    this.live = clients.live;
    this.batch = clients.batch;
  }

  /** 멈춘 봉은 늘 처음부터 다시 구해 같은 봉이면 같은 값이 나오게 하고, 재생할 때는 앞의 계산을 이어받는다(FE-VM-14). */
  async at(index: number, position: JudgePosition, playing: boolean, signal: AbortSignal): Promise<Evaluated> {
    if (!playing) {
      this.close();
      return this.batch.call("evaluate", [this.request(index, position)], signal);
    }
    const holding = position ? `${position.shares}|${position.average}` : "";
    const session = this.session;
    if (session && session.life === this.live.life && session.holding === holding && session.next <= index) {
      const from = session.next;
      session.next = index + 1; // 답을 기다리는 동안 다음 봉이 와도 같은 봉을 두 번 넣지 않는다
      try {
        return await this.live.call("push", [session.id, this.added(from, index + 1)]);
      } catch (error) {
        if (this.session === session) this.session = null;
        throw error;
      }
    }
    this.close();
    const { session: id, result } = await this.live.call("open", [this.request(index, position)]);
    if (signal.aborted) void this.live.call("close", [id]).catch(() => {});
    else this.session = { id, life: this.live.life, next: index + 1, holding };
    return result;
  }

  close(): void {
    const session = this.session;
    this.session = null;
    if (session && session.life === this.live.life) void this.live.call("close", [session.id]).catch(() => {});
  }

  private request(index: number, position: JudgePosition): EvaluateRequest {
    const { source, check, feed, leader, relations } = this.input;
    const { bars } = feed;
    const start = warmupStart(bars, index, check);
    const packed = [packBars(bars, feed.code, feed.interval, start, index + 1)];
    if (leader) packed.push(packBars(leader.bars, leader.code, leader.interval, ...leaderSlice(leader.bars, bars.t[start], bars.t[index], check.warmup_bars)));
    return { source, code: feed.code, bars: packed, relations, position: { shares: position?.shares ?? 0, avg_entry_price: position?.average ?? null }, orders: null };
  }

  /** 앞의 봉 뒤로 새로 끝난 봉만. */
  private added(from: number, to: number): VmBars[] {
    const { feed, leader } = this.input;
    const { bars } = feed;
    const packed = [packBars(bars, feed.code, feed.interval, from, to)];
    if (leader) packed.push(packBars(leader.bars, leader.code, leader.interval, leader.bars.lowerBound(bars.t[from - 1] + 1), leader.bars.lowerBound(bars.t[to - 1] + 1)));
    return packed;
  }
}
