import { useEffect, useState, useSyncExternalStore } from 'react';
import { lastHeard, listen, rereadAll, useLiveState } from '../api/live';
import type { Epoch, Status } from '../api/types';
import { serverNow, syncClock } from './clock';
import { shared } from './shared';

/** 보여 주는 날과, 그날 정규장의 시세가 있는지. 이것이 바뀌면 앞서 읽어 둔 것은 모두 지난 이야기다 */
const shownDay = ({ day, days }: Status) => `${day} ${days.includes(day)}`;

const status = shared<Status>(
  '/status',
  (set) =>
    listen('status', (next) => {
      const was = status.get();
      syncClock(next.now);
      set(next);
      if (was && shownDay(was) !== shownDay(next)) rereadAll();
    }),
  (first) => {
    syncClock(first.now); // 채널은 5초마다 온다. 그 전에도 맞는 시각을 보여 준다
    return first;
  },
);

/** 서버의 상태. 몇 군데에서 불러도 요청은 하나다. 처음 받기 전에는 undefined */
export const useStatus = (): Status | undefined => status.use().data;
export const reloadStatus = status.reload;

/** 지금 읽는 시세에 이것이 있는지. 서버의 말을 듣기 전에는 있다고 보고 기다린다 */
export const useHas = (what: keyof Status['has']): boolean =>
  useSyncExternalStore(status.subscribe, () => status.get()?.has[what] ?? true);

/** 보여 주는 날의 정규장이 아직 열리지 않았는지. 저장된 거래일이 하나도 없을 때만 그렇고, 그날의 값을 물으면 서버는 404 로 답한다 */
export const useUnopened = (): boolean =>
  useSyncExternalStore(status.subscribe, () => {
    const now = status.get();
    return now !== undefined && !now.days.includes(now.day);
  });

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

export function useLink(): Link {
  const socket = useLiveState();
  const now = useStatus();
  if (socket === 'lost') return 'lost';
  if (!now || socket === 'connecting') return 'wait';
  return now.feed.state;
}

/** 서버의 말을 마지막으로 들은 때를 서버의 시각으로. 끊긴 동안 화면의 숫자는 이때에 멈춰 있다 */
export const heardUntil = (): Epoch => serverNow() - (Date.now() - lastHeard()) / 1_000;
