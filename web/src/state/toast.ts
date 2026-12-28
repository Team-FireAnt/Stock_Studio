import type { Alert } from '../api/types';
import { createStore, useStore } from './store';

export interface ToastInput {
  title?: string;
  text: string;
  level?: Alert['level'];
  /** 누르면 알림이 닫힌다 */
  action?: { label: string; onClick: () => void };
}
export interface ToastItem extends ToastInput {
  id: number;
  level: Alert['level'];
}

const MAX = 3; // 이보다 많으면 오래된 것부터 치운다
let last = 0;
const toasts = createStore<ToastItem[]>([]);

export const useToasts = () => useStore(toasts);
export const closeToast = (id: number) => toasts.set((list) => list.filter((t) => t.id !== id));

/** 화면 아래에 잠깐 띄운다. toast('저장했어요') */
export function toast(input: string | ToastInput) {
  const item: ToastItem = { level: 'info', ...(typeof input === 'string' ? { text: input } : input), id: ++last };
  toasts.set((list) => [...list, item].slice(-MAX));
}

/** 실패한 요청을 알린다. api 함수의 catch 에 그대로 넘긴다 */
export const toastError = (e: unknown) => toast({ level: 'bad', text: e instanceof Error ? e.message : String(e) });
