import { useEffect, useState } from "react";
import { createSavedStore, createStore, useStore } from "./store";
import type { ChartInterval } from "./types";

// 이 브라우저에만 두는 화면 설정(명세 9장).

export type Theme = "dark" | "light";
const preferred: Theme = typeof matchMedia !== "undefined" && matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
export const theme = createSavedStore<Theme>("theme", preferred);

function applyTheme(): void {
  if (typeof document !== "undefined") document.documentElement.dataset.theme = theme.get();
}
theme.subscribe(applyTheme);
applyTheme();
export const useTheme = () => useStore(theme);

export type SidePanel = "watch" | "holdings" | "recent";
export const sidePanel = createSavedStore<SidePanel | null>("side", "watch");

const RECENT_STOCKS = 15; // FE-SHELL-05
const RECENT_SEARCHES = 8; // FE-SHELL-02
export const recentStocks = createSavedStore<string[]>("recent-stocks", []);
export const recentSearches = createSavedStore<string[]>("recent-searches", []);

const toFront = (list: string[], code: string, limit: number) => [code, ...list.filter((item) => item !== code)].slice(0, limit);
export function visitStock(code: string): void {
  recentStocks.set((now) => (now[0] === code ? now : toFront(now, code, RECENT_STOCKS)));
}
export function rememberSearch(code: string): void {
  recentSearches.set((now) => toFront(now, code, RECENT_SEARCHES));
}

export const chartInterval = createSavedStore<ChartInterval>("chart:interval", "5m");

export interface RunSettings { codes: string[]; fee: number; tax: number }
export const runSettings = createSavedStore<RunSettings>("run", { codes: [], fee: 0.015, tax: 0.2 });

const width = createStore(typeof window === "undefined" ? 1440 : window.innerWidth);
if (typeof window !== "undefined") {
  window.addEventListener("resize", () => width.set(window.innerWidth));
}
/** 창의 폭. 화면마다 배치를 바꾸는 데 쓴다(FE-UI-02). */
export const useWindowWidth = () => useStore(width);

export type WidthClass = "wide" | "middle" | "narrow";
export function widthClass(value: number): WidthClass {
  if (value >= 1240) return "wide";
  return value >= 960 ? "middle" : "narrow";
}
export const useWidthClass = () => widthClass(useWindowWidth());

/** 요소가 화면에 보이는지. 보이는 줄의 시세만 받는 데 쓴다(FE-TICK-09). */
export function useVisible<E extends Element>(): [ref: (element: E | null) => void, visible: boolean] {
  const [element, setElement] = useState<E | null>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { rootMargin: "60px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);
  return [setElement, visible];
}

/** 1초마다 다시 그린다. 시계와 "몇 분 전"에 쓴다. */
export function useEverySecond(): void {
  const [, tick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => tick((count) => count + 1), 1000);
    return () => clearInterval(timer);
  }, []);
}
