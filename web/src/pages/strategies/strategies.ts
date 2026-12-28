import { useEffect } from 'react';
import { api, ApiError } from '../../api/client';
import { onReconnect } from '../../api/live';
import type { Strategy } from '../../api/types';
import { isBlank } from '../../editor/cards';
import { copyName } from '../../state/names';
import { createSavedStore } from '../../state/store';
import { create, put, strategies, useStrategyList, wrote } from '../../state/strategies';
import { saveBeforeStart } from '../../state/switching';
import { SavedDrafts } from './drafts';
import { isStarter } from './examples';
import { keyOf, StrategyFile, type Remote } from './file';
import { chatOf, forgetChat, moveChat } from './talk';

// ---- 목록 --------------------------------------------------------------------

/** 서버에서 읽어서 이미 살펴본 줄. 화면이 목록을 먼저 바꿀 때 딸려 오는 옛 줄로 코드를 되돌리지 않는다 */
const seen = new WeakSet<Strategy>();

/** 목록을 읽는다. 다른 곳에서 고친 코드와, 이 탭이 새로 고치기 전에 저장하지 못한 코드도 여기서 챙긴다 */
export function useStrategies(): ReturnType<typeof useStrategyList> {
  const state = useStrategyList();
  useEffect(() => {
    for (const row of state.data ?? []) {
      if (seen.has(row)) continue;
      seen.add(row);
      const file = files.get(row.id);
      if (file?.key === keyOf(row)) file.receive(row.source);
      else if (drafts.has(keyOf(row))) fileOf(row); // 열면 스스로 저장한다
    }
  }, [state.data]);
  return state;
}

const isId = (v: unknown): v is number | null => v === null || Number.isInteger(v);
/** 마지막으로 연 전략. 주소에 번호가 없으면 이것을 연다 */
export const lastOpened = createSavedStore<number | null>('stock-studio.strategies.last', null, isId);

// ---- 고치고 있는 것 ---------------------------------------------------------------

const files = new Map<number, StrategyFile>();
const path = (id: number) => `/strategies/${id}`;

const remote: Remote = {
  read: (id) => api.get<Strategy>(path(id)),
  write: (id, source, base) => api.put<Strategy>(path(id), { source, base }),
};

const drafts = new SavedDrafts(() => localStorage, tabName());

/** 이 탭의 이름. 새로 고쳐도 그대로다 */
function tabName(): string {
  const made = Math.random().toString(36).slice(2);
  try {
    const name = sessionStorage.getItem('stock-studio.tab') ?? made;
    sessionStorage.setItem('stock-studio.tab', name);
    return name;
  } catch {
    return made; // 저장 공간이 막혀 있다. 초안도 남길 수 없다
  }
}

const unsaved = () => [...files.values()].filter((f) => f.dirty);

onReconnect(() => unsaved().forEach((f) => void f.save()));
// 초안이 남아 있으면 묻지 않고 닫아도 된다. 다시 열면 이어서 저장한다
window.addEventListener('beforeunload', (e) => drafts.lost && unsaved().length > 0 && e.preventDefault());

/** 전략의 지금 코드. 처음 여는 전략이면 서버에서 읽은 것으로 시작한다 */
export function fileOf(row: Strategy): StrategyFile {
  let file = files.get(row.id);
  if (file?.key !== keyOf(row)) {
    file?.close();
    files.set(row.id, (file = new StrategyFile(row, remote, drafts, put)));
  }
  return file;
}
/** 이미 연 전략의 코드. 다른 곳에서 지워 목록에 없어도 남아 있다 */
export const openedFile = (id: number) => files.get(id);
/** 화면에 보이는 코드. 고치고 있으면 아직 저장하지 않은 것까지 들어 있다 */
const codeOf = (row: Strategy) => files.get(row.id)?.source ?? row.source;

saveBeforeStart(async (id) => {
  const file = files.get(id);
  if (!file || (await file.save())) return null;
  const { theirs, error } = file.state.get();
  return theirs !== null ? '다른 곳에서도 이 전략을 고쳤어요. 어느 코드를 남길지 먼저 골라 주세요.' : (error?.message ?? '');
});

// ---- 만들고, 고치고, 지우기 -----------------------------------------------------------

/** 이 종목의 첫 코드로 만들어 두고 아직 고치지 않은 전략 */
export const untouched = (stock: string) => strategies.get()?.find((s) => isStarter(codeOf(s), stock));

/** 만들어 두고 이름도 코드도 대화도 손대지 않은 전략인지 */
const isFresh = (row: Strategy) =>
  /^새 전략( \d+)?$/.test(row.name) && isBlank(codeOf(row)) && chatOf(keyOf(row)).get().length === 0;
/** 빈 전략. 손대지 않은 것이 있으면 그것을 주어서, 누를 때마다 "새 전략 2, 3, 4"가 쌓이지 않게 한다 */
export const blank = async () => strategies.get()?.find(isFresh) ?? create('새 전략');

export const copy = (row: Strategy) => create(copyName(row.name), codeOf(row));

export async function rename(row: Strategy, name: string): Promise<void> {
  const file = files.get(row.id);
  if (file && !(await file.save())) throw new ApiError('고친 코드를 저장하지 못해서 이름을 바꿀 수 없어요. 먼저 저장해 주세요.', 409);
  const next = await api.put<Strategy>(path(row.id), { name });
  file?.receive(next.source);
  put(next);
}

export async function remove(row: Strategy): Promise<void> {
  await api.del(path(row.id));
  forget(row.id, keyOf(row));
  forgetChat(keyOf(row));
  wrote((rows) => rows.filter((r) => r.id !== row.id));
}

/** 지워진 전략이다. 더 저장하지 않고 초안도 치운다 */
function forget(id: number, key: string) {
  files.get(id)?.close();
  files.delete(id);
  drafts.forget(key);
}

/**
 * 제자리에 저장할 수 없는 코드를 새 전략으로 남긴다.
 * 다른 곳에서 고쳤으면 본래 전략은 그쪽 코드로 두고, 다른 곳에서 지웠으면 이름과 대화까지 이어받는다.
 */
export async function saveAsNew(file: StrategyFile, name: string): Promise<Strategy> {
  if (file.state.get().theirs !== null) {
    const made = await create(copyName(name), file.source);
    file.takeTheirs();
    return made;
  }
  strategies.set((rows) => rows?.filter((r) => r.id !== file.id));
  const made = await create(name, file.source);
  moveChat(file.key, keyOf(made));
  forget(file.id, file.key);
  return made;
}
