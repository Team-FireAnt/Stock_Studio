import { ApiError, api } from '../api/client';
import { onReconnect } from '../api/live';
import { createStore, useStore, type Store } from './store';

export interface SharedState<T> {
  data: T | undefined;
  error: ApiError | null;
}
export interface Shared<T> {
  /** 컴포넌트가 떠 있는 동안 값을 읽는다 */
  use: () => SharedState<T>;
  get: () => T | undefined;
  /** 값의 일부만 읽는 훅을 만들 때 쓴다. 듣는 동안은 use 처럼 읽는 곳으로 센다 */
  subscribe: (f: () => void) => () => void;
  /** 서버 응답을 기다리지 않고 값을 바꾼다 */
  set: (next: T | undefined | ((prev: T | undefined) => T | undefined)) => void;
  reload: () => Promise<void>;
}

/**
 * REST 로 한 번 읽고 채널로 계속 고치는 값. 몇 군데에서 읽든 요청과 구독은 하나다.
 * 처음 읽는 곳이 생기면 시작하고, 아무도 읽지 않으면 채널을 끊는다. 다시 읽기 시작하면 REST 부터 새로 읽는다.
 * arrived 는 REST 로 읽은 값을 화면보다 먼저 보고, 화면에 둘 값을 돌려준다. held 는 그때까지 갖고 있던 값이고,
 * before 는 읽기 시작할 때 갖고 있던 값이다. 둘의 차이가 읽는 사이에 채널로 온 것이다.
 */
export function shared<T>(
  path: string,
  follow?: (set: Shared<T>['set']) => () => void,
  arrived: (data: T, held: T | undefined, before: T | undefined) => T = (data) => data,
): Shared<T> {
  const state = createStore<SharedState<T>>({ data: undefined, error: null });
  let readers = 0;
  let stop: (() => void) | null = null;
  let asked = 0;

  const set: Shared<T>['set'] = (next) =>
    state.set((prev) => {
      const data = typeof next === 'function' ? (next as (prev: T | undefined) => T | undefined)(prev.data) : next;
      return data === prev.data ? prev : { data, error: null };
    });

  async function reload() {
    const mine = ++asked;
    const before = state.get().data;
    let next: SharedState<T>;
    try {
      const data = await api.get<T>(path);
      if (mine !== asked) return; // 먼저 보낸 요청이 나중에 도착했다
      next = { data: arrived(data, state.get().data, before), error: null };
    } catch (e) {
      if (mine !== asked) return;
      next = { data: state.get().data, error: e instanceof ApiError ? e : new ApiError(String(e), 0) };
    }
    state.set(next);
  }

  function start() {
    void reload();
    const offs = [follow?.(set), onReconnect(() => void reload())];
    return () => offs.forEach((off) => off?.());
  }

  const counted: Store<SharedState<T>> = {
    ...state,
    subscribe(f) {
      const off = state.subscribe(f);
      readers += 1;
      if (!stop) stop = start();
      else if (readers === 1 && state.get().error) void reload(); // 실패한 채로 다시 열렸다
      return () => {
        off();
        readers -= 1;
        // 화면을 옮기면 곧바로 다시 읽는 일이 많아서, 조금 뒤에도 아무도 없을 때만 끊는다
        setTimeout(() => {
          if (readers > 0) return;
          stop?.();
          stop = null;
        }, 1_000);
      };
    },
  };
  return { use: () => useStore(counted), get: () => state.get().data, subscribe: counted.subscribe, set, reload };
}
