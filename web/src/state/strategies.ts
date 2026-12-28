import { useEffect, useSyncExternalStore } from 'react';
import { api } from '../api/client';
import { listen } from '../api/live';
import type { RunRow, Strategy } from '../api/types';
import { NAME_MAX } from './names';
import { shared } from './shared';
import { createStore, useStore } from './store';

// ---- 켜 둔 것 ------------------------------------------------------------------

/** 켜 둔 전략. 전략 번호 → 켜 둔 모의투자 */
export type On = ReadonlyMap<number, RunRow>;

/**
 * 목록과 함께 읽고, 그 뒤로는 채널로 듣는다. 상단의 등이 언제나 목록을 읽고 있어서 어느 화면에서나 맞는 값이다.
 * 목록에 함께 두지 않은 까닭은 손익이다. 1초에 두 번도 바뀌는데, 그때마다 전략 화면 전체를 다시 그릴 일이 아니다.
 */
const on = createStore<On>(new Map());

export const useOn = () => useStore(on);
/** 이 전략을 켜 둔 것. 꺼져 있으면 undefined */
export const useRunOf = (id: number) => useSyncExternalStore(on.subscribe, () => runOf(id));
export const runOf = (id: number) => on.get().get(id);

const same = (a: RunRow, b: RunRow | undefined) => a.id === b?.id && a.status === b.status;

/** 목록의 답에서 켜 둔 것을 뽑는다. 이미 아는 것은 채널로 더 새로운 손익을 받았을 수 있어서 그대로 둔다 */
export function readOn(rows: readonly Strategy[], known: On): On {
  return new Map(
    rows.flatMap(({ id, run }) => {
      const had = known.get(id);
      return run ? [[id, had && same(run, had) ? had : run]] : [];
    }),
  );
}

/** 켜거나 끄거나 멈춘 것이 있는지. 손익만 바뀐 것은 세지 않는다 */
export const switched = (before: On, after: On) =>
  before.size !== after.size || [...before].some(([id, run]) => !same(run, after.get(id)));

// ---- 목록 --------------------------------------------------------------------

/** 전략을 저장하거나 지우면 다른 탭에 알린다. 받은 탭은 목록을 다시 읽는다 */
const tabs = new BroadcastChannel('stock-studio.strategies');

/** 내 전략. 마지막으로 고친 것부터 */
export const strategies = shared<Strategy[]>(
  '/strategies',
  () => {
    const again = () => void strategies.reload();
    const back = () => document.visibilityState === 'visible' && again(); // 다른 브라우저에서 고쳤을 수 있다
    const off = listen('runs', (rows) => {
      const before = on.get();
      on.set(new Map(rows.map((run) => [run.strategy_id, run])));
      if (switched(before, on.get())) again(); // 켜면서 달라진 것이 목록에도 있다. 가 있던 옛 목록의 답도 이때 버려진다
    });
    tabs.addEventListener('message', again);
    document.addEventListener('visibilitychange', back);
    return () => {
      off();
      tabs.removeEventListener('message', again);
      document.removeEventListener('visibilitychange', back);
    };
  },
  (rows) => {
    on.set(readOn(rows, on.get()));
    return rows;
  },
);

/** 켜 둔 전략의 이름. 켠 뒤에 바꾸었으면 지금 이름이고, 지운 전략이면 켤 때의 이름이다 */
export const nameOf = ({ strategy_id, name }: Pick<RunRow, 'strategy_id' | 'name'>) =>
  strategies.get()?.find((s) => s.id === strategy_id)?.name ?? name;

/** 목록을 보여 주는 화면이 쓴다. 열 때 한 번 더 읽어서, 백테스트 결과처럼 채널로 오지 않는 것도 새것이다 */
export function useStrategyList() {
  const state = strategies.use();
  useEffect(() => {
    if (strategies.get()) void strategies.reload(); // 처음 읽는 중이면 그것으로 넉넉하다
  }, []);
  return { ...state, reload: strategies.reload };
}

/** 서버에 쓴 뒤. 화면은 바로 바꾸고, 쓰기 전에 보낸 목록의 답이 늦게 와도 덮지 않게 다시 읽는다 */
export function wrote(next: (rows: Strategy[]) => Strategy[]) {
  strategies.set((rows) => rows && next(rows));
  void strategies.reload();
  tabs.postMessage(null);
}
export const put = (row: Strategy) => wrote((rows) => rows.map((r) => (r.id === row.id ? row : r)));

/** 새 전략. source 를 비우면 빈 틀로 만들고, 이름이 겹치면 서버가 번호를 붙인다 */
export async function create(name: string, source?: string): Promise<Strategy> {
  const row = await api.post<Strategy>('/strategies', { name: name.slice(0, NAME_MAX), source });
  wrote((rows) => [row, ...rows]);
  return row;
}
