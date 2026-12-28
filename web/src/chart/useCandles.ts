import { useEffect, useMemo, useSyncExternalStore } from 'react';
import type { Epoch, Hours, Timeframe } from '../api/types';
import { serverNow } from '../state/clock';
import { closedCount, sameDay, TIME } from './bars';
import { CandleFeed, type FeedState } from './candleFeed';
import { PeriodFeed } from './periodFeed';
import { TickFeed } from './tickFeed';
import { barEnd, dayEnd, spansDays } from './time';

export interface CandlesState extends FeedState {
  /** 마지막 봉이 아직 만들어지는 중인지 */
  live: boolean;
  /** 실패했을 때 처음부터 다시 읽는다 */
  reload: () => void;
  /** 더 오래된 봉을 앞에 붙인다. 읽는 중이거나 더 없으면 아무 일도 하지 않는다 */
  loadOlder: () => void;
}

/** 종목이나 간격을 오갈 때 빈 차트 대신 먼저 보여 주려고 최근에 본 봉을 기억한다. */
const feeds = new Map<string, CandleFeed>();
const KEEP = 20;

function feedOf(symbol: string, tf: Timeframe, hours: Hours, until: Epoch | null): CandleFeed {
  const key = [symbol, tf, hours, until].join(' ');
  let feed = feeds.get(key);
  if (!feed) {
    const Feed = tf === 'tick' ? TickFeed : spansDays(tf) ? PeriodFeed : CandleFeed;
    feeds.set(key, (feed = new Feed(symbol, tf, hours, until)));
    for (const [old, f] of feeds) if (feeds.size > KEEP && f.idle && f !== feed) feeds.delete(old);
  }
  return feed;
}

const NOTHING: FeedState = { bars: [], prevClose: null, loading: false, error: null };
const nothing = () => {};
const never = () => nothing;

/**
 * 차트에 넣을 봉을 읽는다. 옛 봉을 이어 붙이고, 실시간 봉을 합치고, 연결이 끊겼다 이어지면 다시 읽는다.
 * symbol 이 null 이면 쉰다. at 을 주면 그 시각까지 끝난 봉만 돌려주고 실시간으로 바뀌지 않는다(디버거와 재생).
 */
export function useCandles(symbol: string | null, tf: Timeframe, options: { hours?: Hours; at?: Epoch | null } = {}): CandlesState {
  const { hours = 'regular', at = null } = options;
  const feed = symbol === null ? null : feedOf(symbol, tf, hours, at === null ? null : dayEnd(at));
  const { bars: all, prevClose, loading, error } = useSyncExternalStore(feed?.subscribe ?? never, feed?.get ?? (() => NOTHING));

  useEffect(() => {
    if (at !== null) feed?.cover(at);
  }, [feed, at]);

  // at 이 바뀌어도 보이는 봉이 그대로면 같은 배열을 돌려주어 차트가 다시 계산하지 않게 한다
  const count = at === null ? all.length : closedCount(all, tf, at);
  const bars = useMemo(() => (count === all.length ? all : all.slice(0, count)), [all, count]);
  const last = bars.at(-1);
  return {
    bars, loading, error,
    prevClose: last && sameDay(last, all.at(-1)!) ? prevClose : null, // 장이 열리기 전 시각이면 마지막 봉은 전날 것이다
    live: at === null && last !== undefined && barEnd(last[TIME], tf) > serverNow(),
    reload: feed?.reload ?? nothing,
    loadOlder: feed?.loadOlder ?? nothing,
  };
}
