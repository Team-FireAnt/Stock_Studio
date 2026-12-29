import { useSyncExternalStore } from 'react';
import { api } from '../api/client';
import type { Run, RunRequest, RunRow, Strategy } from '../api/types';
import { isBlank } from '../editor/cards';
import { readAccount } from './account';
import { pickStock } from './search';
import { createStore, useStore } from './store';
import { nameOf, runOf, strategies } from './strategies';
import { toast, toastError } from './toast';

/** 전략의 실행 상황. run 을 비우면 켜 둔 것이나 마지막으로 켰던 것이다 */
export const livePath = (strategy: number, run?: number) => `/strategies/${strategy}/live${run === undefined ? '' : `/${run}`}`;

/** 켜 둔 전략이 하는 일 */
export const whatItDoes = (chartOnly: boolean) =>
  chartOnly ? '사고파는 조건이 없어서 차트 표시와 알림만 해요.' : '조건이 맞으면 모의 계좌로 사고팔아요.';

/** 켜거나 끄는 중인 전략 → 그동안 등 옆에 적을 말 */
const busy = createStore<ReadonlyMap<number, string>>(new Map());
export const useSwitching = (id: number) => useSyncExternalStore(busy.subscribe, () => busy.get().get(id));

/** 전략 하나에 일을 시킨다. 마칠 때까지 그 전략은 다시 눌러도 듣지 않는다. 하지 못했으면 알리고 null 을 준다 */
async function during<T>(id: number, word: string, job: () => Promise<T>): Promise<T | null> {
  if (busy.get().has(id)) return null;
  busy.set((now) => new Map(now).set(id, word));
  try {
    return await job();
  } catch (e) {
    toastError(e);
    return null;
  } finally {
    busy.set((now) => new Map([...now].filter(([other]) => other !== id)));
  }
}

/** 서버의 답이 오면 목록도 새로 읽는다. 거절당했을 때도 읽는다. 다른 곳에서 먼저 켜거나 껐다는 뜻일 수 있다 */
const withList = <T>(answer: Promise<T>) => answer.finally(strategies.reload);

// ---- 켜기 --------------------------------------------------------------------

/** 고치던 코드를 저장하고, 저장하지 못했으면 그 까닭을 준다. 전략 화면이 한 번이라도 열린 뒤에만 고치던 코드가 있다 */
let saveOpened: (id: number) => Promise<string | null> = async () => null;
export const saveBeforeStart = (save: typeof saveOpened) => void (saveOpened = save);

/** 창을 띄우기 직전에 할 일. 누른 버튼이 든 판을 닫는 데 쓴다 */
type Before = () => void;

async function start(row: Strategy, restart: boolean, before?: Before): Promise<Run | null> {
  const why = await saveOpened(row.id); // 저장하지 않고 켜면 보이는 것과 다른 코드가 돈다
  if (why !== null) throw new Error(`고친 코드를 저장하지 못해서 켜지 않았어요. ${why}`);
  const saved = strategies.get()?.find((r) => r.id === row.id) ?? row;
  if (isBlank(saved.source)) throw new Error('아직 비어 있는 전략이에요. 조건을 적으면 켤 수 있어요.'); // 오류가 있는 코드는 서버가 거절한다
  let symbol: string | undefined;
  if (saved.needs_stock && !restart) {
    before?.();
    symbol = (await pickStock('어느 종목으로 돌릴까요?'))?.symbol;
    if (!symbol) return null;
  }
  return withList(api.post<Run>('/runs', { strategy_id: row.id, mode: 'paper', symbol, restart } satisfies RunRequest));
}

/** 전략을 켠다. 켜지 않았으면 null */
export const switchOn = (row: Strategy, before?: Before) => during(row.id, '켜는 중', () => start(row, false, before));
/** 켜 둔 전략을 지금 코드로 다시 켠다. 켜지 못하면 켜져 있던 것이 그대로 돌고, null 을 준다 */
export async function switchOnAgain(row: Strategy): Promise<Run | null> {
  const run = await during(row.id, '켜는 중', () => start(row, true));
  if (run) toast({ level: 'good', title: row.name, text: `고친 코드로 다시 켰어요. ${run.status_note}`.trim() });
  return run;
}

// ---- 끄기 --------------------------------------------------------------------

const WORD = { stop: '끄는 중', pause: '멈추는 중', resume: '켜는 중' } as const;
type Action = keyof typeof WORD;

/** 켜 둔 것을 끄거나(stop), 새로 사지 않게 하거나(pause), 다시 사게 한다(resume) */
export const control = (run: RunRow, action: Action) => during(run.strategy_id, WORD[action], () => tell(run, action));

async function tell({ id }: RunRow, action: Action) {
  const run = await withList(api.post<Run>(`/runs/${id}/control`, { action }));
  toast({ title: nameOf(run), text: [action === 'resume' ? '다시 켰어요.' : '', run.status_note].filter(Boolean).join(' ') });
}

/** 어떻게 끌지 묻고 있는 것 */
const question = createStore<RunRow | null>(null);
export const useOffQuestion = () => useStore(question);
export const closeOffQuestion = () => question.set(null);

// ---- 등을 눌렀을 때 --------------------------------------------------------------

/** 꺼져 있으면 켜고 켜져 있으면 끈다. 산 종목을 갖고 있거나 멈춰 둔 전략이면 어떻게 할지 묻는다. go 는 화면을 옮긴다 */
export async function pressLamp(row: Strategy, go: (path: string) => void, before?: Before): Promise<void> {
  const on = runOf(row.id);
  if (!on) {
    const made = await switchOn(row, before);
    if (!made) return;
    toast({
      level: 'good', title: row.name, text: `켰어요. ${made.status_note || whatItDoes(row.chart_only)}`,
      action: { label: '실행 상황', onClick: () => go(livePath(row.id)) },
    });
    return;
  }
  await during(row.id, on.status === 'paused' ? '확인 중' : WORD.stop, async () => {
    const { positions } = await readAccount();
    const run = runOf(row.id);
    if (!run) return; // 계좌를 읽는 사이에 꺼졌다
    if (run.status !== 'paused' && !positions.some((p) => p.run_id === run.id)) return tell(run, 'stop');
    before?.();
    question.set(run);
  });
}
