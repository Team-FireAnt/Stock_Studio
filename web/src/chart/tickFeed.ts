import { listen } from '../api/live';
import type { BarTuple, Epoch, TradeTick } from '../api/types';
import { countBefore, TIME } from './bars';
import { CandleFeed, PAGE } from './candleFeed';
import { barEnd } from './time';

/** 새 체결이 이어질 때 다시 읽는 간격(ms) */
const EVERY = 1_000;
/** 서버가 한 번에 주는 가장 많은 체결의 수 */
const MOST = 2_000;
/** 갖고 있던 체결에 닿을 때까지 거슬러 읽는 횟수 */
const PAGES = 3;
/** 새로 온 것보다 이만큼 더 읽는다. 묻는 사이에도 체결이 온다 */
const SPARE = 50;
/** 한꺼번에 이보다 많이 저장되면 서버는 최근 것만 알려 준다 */
const TOLD = 1_000;
/** 갖고 있을 체결의 수. 왼쪽으로 가서 더 읽은 것은 빼고 센다. 종일 켜 두어도 차트가 느려지지 않게 한다 */
const KEEP = 20_000;

/**
 * 틱 차트의 체결. 하나가 봉 하나다.
 * 체결은 봉과 달리 시각과 거래량으로 새것을 가릴 수 없다. 같은 초에 여러 건이 있고, 늦게 저장된 체결은 앞쪽에 끼어든다.
 * 그래서 실시간으로 온 체결을 붙이지 않는다. 어디부터 달라졌는지만 듣고, 그 초부터 끝까지를 서버에서 다시 읽어 통째로 바꾼다.
 */
export class TickFeed extends CandleFeed {
  /** 이 시각부터 달라졌다. 달라진 것이 없으면 Infinity, 어디부터인지 모르면 -Infinity */
  private since: Epoch = Infinity;
  /** 그사이 새로 온 체결의 수 */
  private heard = 0;
  private busy = false;
  private began = -Infinity;

  protected override listen() {
    return listen(`trades:${this.symbol}`, (trades) => this.onTrades(trades));
  }

  private onTrades(trades: TradeTick[]) {
    const oldest = Math.floor(this.bars[0]?.[TIME] ?? 0); // 그 앞의 체결은 왼쪽으로 가서 읽을 때 함께 온다
    const mine = trades.filter((trade) => trade.t >= oldest);
    if (!mine.length) return;
    this.since = trades.length < TOLD ? Math.min(this.since, ...mine.map((trade) => trade.t)) : -Infinity;
    this.heard += mine.length;
    this.wake();
  }

  private wake() {
    if (!this.busy && !this.idle) this.later(Math.max(0, this.began + EVERY - performance.now()), () => this.catchUp());
  }

  /** 처음 읽을 때와, 듣지 못한 것이 있을 수 있을 때 부른다. */
  protected override async refresh() {
    this.since = -Infinity;
    await this.catchUp();
  }

  /** 겹쳐서 읽으면 늦게 온 옛 답이 새 체결을 지우므로 한 번에 하나만 읽는다. */
  private async catchUp() {
    if (this.busy) return;
    this.busy = true;
    this.began = performance.now();
    const { since, heard } = this;
    this.since = Infinity;
    this.heard = 0;
    const done = await this.readBack(since, heard);
    this.busy = false;
    if (!done) {
      this.since = Math.min(this.since, since); // 다음에 읽을 때 함께 읽는다
      this.heard += heard;
      this.again(() => this.catchUp());
    } else if (this.since < Infinity) this.wake();
  }

  /** 최근 체결부터 since 까지 거슬러 읽어 끝부분을 바꾼다. 실패하면 false */
  private async readBack(since: Epoch, heard: number): Promise<boolean> {
    const { bars: held } = this;
    const last = held.at(-1);
    // 마지막으로 받은 초에는 그 뒤로 체결이 더 있었을 수 있다
    const reach = last ? Math.max(Math.floor(held[0]![TIME]), Math.min(since, Math.floor(last[TIME]))) : Infinity;
    let count = last ? Math.min(MOST, held.length - countBefore(held, reach) + heard + SPARE) : PAGE;
    let from: Epoch | null = null; // 여기부터 끝까지 빠짐없이 읽었다
    let fresh: BarTuple[] = [];
    let prevClose: number | null = null;
    let more = true;
    for (let n = 0; n < PAGES && (from === null || from > reach); n++) {
      const page = await this.read(count, from);
      if (!page) return false;
      if (from === null) prevClose = page.prev_close;
      fresh = from === null ? page.bars : [...page.bars, ...fresh.slice(countBefore(fresh, from))];
      more = page.more;
      from = more ? barEnd(page.bars[0]![TIME], 'tick') : -Infinity; // 구간의 첫 초는 앞이 잘렸을 수 있다
      count = MOST;
    }
    this.join(fresh, from!, more);
    this.ready = true;
    this.publish({ prevClose, error: null });
    return true;
  }

  private join(fresh: BarTuple[], from: Epoch, more: boolean) {
    const last = this.bars.at(-1);
    // 오래 끊겨 사이가 비면 앞의 체결을 버린다. 버린 체결은 왼쪽으로 가면 다시 읽는다
    const kept = last && from <= last[TIME] ? this.bars.slice(0, countBefore(this.bars, from)) : [];
    if (kept.length) this.bars = [...kept, ...fresh.slice(countBefore(fresh, from))];
    else [this.bars, this.more] = [fresh, more];
    const most = KEEP + this.older;
    if (this.bars.length > most + MOST) [this.bars, this.more] = [this.bars.slice(-most), true]; // 한 건마다 자르면 축의 글자가 계속 옮겨 다닌다
  }
}
