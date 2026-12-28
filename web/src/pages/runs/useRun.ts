import { useSyncExternalStore } from 'react';
import { RunFeed, type RunState } from './runFeed';

/** 다른 화면에 다녀와도 되감기 전의 체결 표시가 시간 막대에 남아 있게, 최근에 본 실행을 기억한다. */
const feeds = new Map<number, RunFeed>();
const KEEP = 5;

function feedOf(id: number): RunFeed {
  let feed = feeds.get(id);
  if (!feed) {
    feeds.set(id, (feed = new RunFeed(id)));
    for (const [old, f] of feeds) if (feeds.size > KEEP && f.idle && f !== feed) feeds.delete(old);
  }
  return feed;
}

/** 실행 하나를 실시간으로 읽는다. 이어서 보는 방법은 runFeed.ts 에 있다. */
export function useRun(id: number): RunState & { reload: () => void } {
  const feed = feedOf(id);
  const state = useSyncExternalStore(feed.subscribe, feed.get);
  return { ...state, reload: feed.reload };
}
