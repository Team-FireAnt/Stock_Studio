import { listen } from '../api/live';
import type { BarTuple, Epoch, PeriodFrame } from '../api/types';
import { CLOSE, TIME, withDay } from './bars';
import { CandleFeed, RECENT } from './candleFeed';
import { dayOf } from './time';

/**
 * 주·월·년 봉. 이 봉들의 실시간 채널은 없어서, 그날의 일봉을 듣고 마지막 봉을 만든다.
 * 서버는 마지막 봉을 둘로 나누어 준다. 지금 보여 주는 거래일의 것과, 그 앞의 것(base)이다.
 */
export class PeriodFeed extends CandleFeed {
  private rest: BarTuple | null = null;
  /** rest 가 빼고 센 날. 모르면 null */
  private restDay: number | null = null;
  /** 마지막으로 들은 일봉의 날 */
  private day: number | null = null;

  protected override listen() {
    return listen(`candle:${this.symbol}:1d`, ({ bar }) => this.onDay(bar));
  }

  private onDay(bar: BarTuple) {
    this.day = dayOf(bar[TIME]);
    if (this.day === this.restDay) this.onBar(withDay(this.rest, bar, this.tf as PeriodFrame));
    else if (this.ready) this.later(0, () => this.refresh(RECENT));
  }

  protected override async read(count: number, before: Epoch | null) {
    const { day } = this;
    const page = await super.read(count, before);
    if (!page || before !== null) return page;
    // 서버는 새 거래일로 넘어간 뒤에 그날의 봉을 보낸다. 그래서 그날의 봉을 듣고 나서 물은 답이어야 base 가 그날을 뺀 것이다
    [this.rest, this.restDay] = [page.base, day];
    return { ...page, prev_close: (page.base ?? page.bars.at(-2))?.[CLOSE] ?? null };
  }
}
