import { createStore } from "./store";

export type ToastTone = "info" | "good" | "warn" | "bad";
export interface Toast { id: number; tone: ToastTone; text: string; link?: { to: string; label: string } }

export const toasts = createStore<Toast[]>([]);
let next = 1;

/** 한 번에 3개까지, 4초(경고와 오류는 8초) 보인다(FE-UI-07). */
export function showToast(text: string, tone: ToastTone = "info", link?: Toast["link"]): void {
  const same = toasts.get().find((toast) => toast.text === text);
  if (same) dismissToast(same.id);
  const toast: Toast = { id: next++, tone, text, link };
  toasts.set((now) => [...now, toast].slice(-3));
  setTimeout(() => dismissToast(toast.id), tone === "warn" || tone === "bad" ? 8000 : 4000);
}

export function dismissToast(id: number): void {
  toasts.set((now) => (now.some((toast) => toast.id === id) ? now.filter((toast) => toast.id !== id) : now));
}
