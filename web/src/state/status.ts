import { useEffect, useState, useSyncExternalStore } from 'react';
import { lastHeard } from '../api/live';
import type { Epoch, Status } from '../api/types';
import { isRegular } from '../chart/time';
import { kst } from '../format';
import { serverNow } from './clock';
import { createStore } from './store';

/**
 * 화면이 함께 보는 상태. 서버가 알려 주는 곳이 없어서 이 컴퓨터의 시각으로 만든다.
 * 정규장인지는 평일 9시부터 15시 30분까지로만 본다. 쉬는 날은 알려 주는 곳이 없어 모른다. 체결, 지수, 뉴스, 공시는 받는 곳이 없다.
 */
function local(): Status {
  const now = Math.floor(serverNow());
  const { day } = kst(now);
  const weekday = ![0, 6].includes(new Date((now + 9 * 3_600) * 1_000).getUTCDay());
  return {
    mode: 'collector', label: '시세 서버', has: { trades: false, book: true, index: false, news: false, filings: false },
    now, day, days: [day], phase: weekday && isRegular(now) ? 'regular' : 'closed', phase_label: '',
    feed: { state: 'closed', last_recv: null, lag_s: null, poll_ms: null }, symbols: 0, ai: 'rules', slack: false,
  };
}

const status = createStore<Status>(local());
/** 날짜가 바뀌면 따라간다 */
setInterval(() => status.set(local()), 60_000);

/** 화면이 함께 보는 상태 */
export const useStatus = (): Status | undefined => useSyncExternalStore(status.subscribe, status.get);
export const reloadStatus = async () => status.set(local());

/** 지금 읽는 시세에 이것이 있는지 */
export const useHas = (what: keyof Status['has']): boolean => useSyncExternalStore(status.subscribe, () => status.get().has[what]);

/** 보여 주는 날의 정규장이 아직 열리지 않았는지. 알려 주는 곳이 없어 언제나 아니라고 본다 */
export const useUnopened = (): boolean => false;

/** 서버 시각(epoch 초). 1초마다 다시 그린다 */
export function useNow(): Epoch {
  const [now, setNow] = useState(() => Math.floor(serverNow()));
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      const at = serverNow();
      setNow(Math.floor(at));
      timer = setTimeout(tick, 1_005 - (at % 1) * 1_000); // 다음 초가 막 시작했을 때
    };
    tick();
    return () => clearTimeout(timer);
  }, []);
  return now;
}

/**
 * 화면의 숫자가 지금 것인지.
 * live 새 시세가 들어옴, stale 장중인데 시세가 끊김, closed 장이 닫힘, ended 파일의 시세가 끝남, lost 서버와 끊김, wait 아직 모름
 */
export type Link = Status['feed']['state'] | 'lost' | 'wait';

export const useLink = (): Link => useSyncExternalStore(status.subscribe, () => status.get().feed.state);

/** 서버의 말을 마지막으로 들은 때를 서버의 시각으로. 끊긴 동안 화면의 숫자는 이때에 멈춰 있다 */
export const heardUntil = (): Epoch => serverNow() - (Date.now() - lastHeard()) / 1_000;
