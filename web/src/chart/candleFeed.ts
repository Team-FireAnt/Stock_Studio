import { barOf, candlesOf, fetchCandles, intervalOf } from '../api/candles';
import { ApiError, unlinked } from '../api/client';
import { onReconnect } from '../api/live';
import { watchLive } from '../api/liveCandles';
import type { BarTuple, Candles, Epoch, Hours, MinuteFrame, Timeframe } from '../api/types';
import { serverNow } from '../state/clock';
import { mergeBar, mergePage, sameDay, TIME } from './bars';
import { isRegular } from './time';

export interface FeedState {
  bars: BarTuple[];
  /** 마지막 날의 전일 종가. 주·월·년 봉에서도 지난주의 종가가 아니다 */
  prevClose: number | null;
  /** 첫 봉을 기다리는 중 */
  loading: boolean;
  /** 마지막 읽기가 실패했다. 이미 받은 봉은 그대로 있다 */
  error: ApiError | null;
}

/** 한 번에 읽는 봉의 수 */
export const PAGE = 600;
/** 끝난 봉을 확인하려고 다시 읽는 봉의 수 */
export const RECENT = 10;
/** 새 봉이 생기고 나서 끝난 봉을 다시 읽기까지 기다리는 시간(ms) */
const SETTLE = 3_000;
/** 보던 봉을 다시 읽지 못했을 때 스스로 다시 해 보기까지 기다리는 시간(ms) */
const AGAIN = 5_000;

/**
 * 종목 하나, 단위 하나의 봉. REST 로 읽은 구간과 실시간으로 받은 봉을 하나로 합친다.
 * 듣는 곳이 있는 동안에만 서버와 이야기하고, 아무도 듣지 않으면 가진 봉만 기억한다.
 * 분봉과 일봉은 이대로 쓰고, 실시간으로 받는 것이 다른 주·월·년 봉(PeriodFeed)과 틱(TickFeed)은 여기서 몇 가지만 바꾼다.
 */
export class CandleFeed {
  private state: FeedState = { bars: [], prevClose: null, loading: true, error: null };
  protected bars: BarTuple[] = [];
  /** 첫 구간을 받았는지. 그 전에 온 실시간 봉은 모아만 두고 보여 주지 않는다 */
  protected ready = false;
  protected more = true;
  /** 왼쪽으로 가서 더 읽은 봉의 수 */
  protected older = 0;
  private paging = false;
  private readAt = 0;
  /** 여기까지는 서버에서 이어서 읽어 빠진 봉이 없다. 실시간으로 받은 봉은 사이가 비어 있을 수 있어 세지 않는다 */
  private solidTo: Epoch = -Infinity;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private stop: (() => void) | null = null;
  private readonly readers = new Set<() => void>();

  /** until 을 주면 그 시각 앞의 봉만 읽고 실시간으로 바뀌지 않는다. */
  constructor(
    protected readonly symbol: string,
    protected readonly tf: Timeframe,
    private readonly hours: Hours,
    private readonly until: Epoch | null,
  ) {}

  readonly get = () => this.state;

  readonly subscribe = (f: () => void) => {
    this.readers.add(f);
    this.stop ??= this.start();
    return () => {
      this.readers.delete(f);
      // 화면을 옮기면 곧바로 다시 듣는 일이 많아서, 조금 뒤에도 아무도 없을 때만 끊는다
      setTimeout(() => {
        if (this.readers.size) return;
        this.stop?.();
        this.stop = null;
      }, 1_000);
    };
  };

  get idle() {
    return this.stop === null;
  }

  private start(): () => void {
    void this.refresh();
    if (this.until !== null) return () => {};
    const offs = [this.listen(), onReconnect(this.reload)];
    return () => {
      offs.forEach((off) => off());
      clearTimeout(this.timer);
      this.timer = undefined;
    };
  }

  /**
   * 새로 생긴 봉을 듣는다. 돌려준 함수를 부르면 그만 듣는다.
   * 시세 서버의 장중 봉은 1분봉뿐이다. 다른 길이의 차트는 1분봉이 끝날 때마다 끝난 봉을 다시 읽는다.
   */
  protected listen(): () => void {
    return watchLive(this.symbol, (message) => {
      if (message.type === 'error') return;
      if (this.tf !== '1m') {
        if (message.type === 'candle' && this.ready) this.later(SETTLE, () => this.refresh(RECENT));
        return;
      }
      (message.type === 'history' ? message.candles : [message.candle]).forEach((c) => this.onBar(barOf(c)));
    });
  }

  /** ms 뒤에 다시 읽는다. 이미 기다리고 있으면 그대로 둔다. */
  protected later(ms: number, read: () => Promise<void>) {
    this.timer ??= setTimeout(() => {
      this.timer = undefined;
      void read();
    }, ms);
  }

  /**
   * 보던 봉을 다시 읽지 못했을 때, 듣는 동안은 잠시 뒤 스스로 다시 해 본다. 연결이 막 이어졌을 때는 서버도 바빠서 실패하기 쉬운데,
   * 일봉처럼 새 봉이 드문 차트에는 실패했다는 말이 종일 남는다.
   */
  protected again(read: () => Promise<void>) {
    if (this.ready && !this.idle) this.later(AGAIN, read);
  }

  /** 처음부터 다시 읽는다. 실패한 뒤나 연결이 끊겼다 이어졌을 때 쓴다. */
  readonly reload = () => {
    if (this.state.error) this.publish({ error: null, loading: !this.ready });
    void this.refresh();
  };

  /** 왼쪽 끝에 가까워졌을 때 더 오래된 봉을 앞에 붙인다. */
  readonly loadOlder = () => {
    const oldest = this.bars[0];
    if (this.paging || !this.more || !this.ready || !oldest) return;
    this.paging = true;
    void this.read(PAGE, oldest[TIME])
      .then((page) => {
        if (!page || this.bars[0]![TIME] !== oldest[TIME]) return; // 읽는 사이에 앞의 봉을 버렸으면 이어지지 않는다
        this.more = page.more;
        this.older += page.bars.length;
        this.bars = [...page.bars, ...this.bars];
        this.publish({ error: null });
      })
      .finally(() => {
        this.paging = false;
      });
  };

  /** 오늘 안에서 시각을 앞으로 옮길 때, 마지막으로 읽은 뒤에 생긴 봉이 필요하면 다시 읽는다. */
  cover(at: Epoch) {
    if (this.ready && at > this.readAt) void this.refresh();
  }

  protected async refresh(count = PAGE): Promise<void> {
    const at = serverNow();
    const page = await this.read(count, this.until);
    if (!page) return this.again(() => this.refresh(count));
    this.readAt = at;
    const first = page.bars[0]?.[TIME];
    if (first !== undefined) {
      // 컴퓨터가 잠들어 있던 사이에 봉이 많이 생기면 읽은 구간이 갖고 있던 봉에 닿지 않는다.
      // 넉넉히 다시 읽고, 그래도 닿지 않으면 앞의 봉을 버린다. 버린 봉은 왼쪽으로 가면 다시 읽는다
      const hole = first > this.solidTo;
      if (hole && count < PAGE) return this.refresh();
      this.bars = mergePage(hole ? this.bars.filter((b) => b[TIME] > first) : this.bars, page.bars);
      this.solidTo = page.bars.at(-1)![TIME];
    }
    if (this.bars[0]?.[TIME] === first) this.more = page.more; // 이번에 읽은 구간이 가장 오래된 봉이다
    this.ready = true;
    this.publish({ prevClose: page.prev_close, error: null });
  }

  protected onBar(bar: BarTuple) {
    if (this.hours === 'regular' && !isRegular(bar[TIME])) return; // 채널은 장 시작 전과 장 마감 뒤의 봉도 보낸다
    const last = this.bars.at(-1);
    this.bars = mergeBar(this.bars, bar);
    if (!this.ready) return;
    if (last && bar[TIME] > last[TIME]) {
      // 밀린 값이 있으면 채널의 마지막 값만 온다. 방금 끝난 봉의 마지막 체결이 빠졌을 수 있다
      this.later(SETTLE, () => this.refresh(RECENT));
    }
    this.publish(last && !sameDay(last, bar) ? { prevClose: null } : {}); // 어제의 기준은 오늘 봉에 맞지 않는다
  }

  /** 시세 서버에서 읽은 끝난 봉 한 구간. 실패하면 error 에 적고 null 을 돌려준다. */
  protected async read(count: number, before: Epoch | null): Promise<Candles | null> {
    try {
      const interval = intervalOf(this.tf as MinuteFrame | '1d');
      if (!interval) throw unlinked(); // 시세 서버가 주지 않는 길이의 봉이다
      const page = await fetchCandles({ code: this.symbol, interval, before: before ?? undefined, count });
      // 정규장만 볼 때는 장 시작 전과 장 마감 뒤의 봉을 뺀다. 일봉은 session 이 null 이다
      const candles = this.hours === 'regular' ? page.candles.filter((c) => c.session === 'regular' || c.session === null) : page.candles;
      return candlesOf({ ...page, candles }, this.symbol, this.tf as MinuteFrame);
    } catch (e) {
      this.publish({ loading: false, error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
      return null;
    }
  }

  protected publish(patch: Partial<FeedState>) {
    this.state = { ...this.state, ...(this.ready ? { bars: this.bars, loading: false } : {}), ...patch };
    this.readers.forEach((f) => f());
  }
}
