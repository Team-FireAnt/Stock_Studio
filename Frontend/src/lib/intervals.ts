import { addDays, dayOf, dayStart, kstParts, weekdayOf } from "./clock";
import type { ChartInterval, Interval } from "./types";

const KST = 9 * 3600;

export const MINUTE_INTERVALS: Interval[] = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m"];
export const LONG_INTERVALS: Interval[] = ["1d", "1w", "1mo", "1y"];

const LABELS: Record<ChartInterval, string> = {
  "1m": "1분", "3m": "3분", "5m": "5분", "10m": "10분", "15m": "15분", "30m": "30분",
  "60m": "60분", "120m": "120분", "240m": "240분", "1d": "일", "1w": "주", "1mo": "월", "1y": "년", tick: "틱",
};
const BAR_LABELS: Record<string, string> = { "1d": "일봉", "1w": "주봉", "1mo": "월봉", "1y": "년봉", tick: "틱" };

export const intervalLabel = (interval: ChartInterval): string => LABELS[interval];
export const barLabel = (interval: ChartInterval): string => BAR_LABELS[interval] ?? `${LABELS[interval]}봉`;

export function minutesOf(interval: ChartInterval): number | null {
  return interval.endsWith("m") ? Number(interval.slice(0, -1)) : null;
}

export const isIntraday = (interval: ChartInterval): boolean => interval === "tick" || minutesOf(interval) !== null;

/**
 * 체결 시각이 드는 봉의 끝난 시각. 분봉의 칸은 한국 시각 0시부터 나눈다.
 * 하루보다 긴 봉은 달력(쉬는 날)을 모르므로 대강의 끝이다. 서버의 봉과는 periodKey로 맞춘다.
 */
export function barEnd(interval: Interval, t: number): number {
  const minutes = minutesOf(interval);
  if (minutes !== null) {
    const length = minutes * 60;
    return (Math.floor((t + KST) / length) + 1) * length - KST;
  }
  const day = dayOf(t);
  const close = (lastDay: string) => dayStart(lastDay) + 20 * 3600;
  if (interval === "1d") return close(day);
  if (interval === "1w") {
    const friday = addDays(day, (5 - weekdayOf(day) + 7) % 7);
    return close(friday);
  }
  const { year, month } = kstParts(t);
  if (interval === "1mo") {
    const next = month === 12 ? `${year + 1}-01-01` : `${year}-${String(month + 1).padStart(2, "0")}-01`;
    return close(addDays(next, -1));
  }
  return close(`${year}-12-31`);
}

/** 같은 봉인지 가리는 이름. 분봉은 끝난 시각, 긴 봉은 그 기간이다. */
export function periodKey(interval: Interval, barTime: number): number {
  if (minutesOf(interval) !== null) return barTime;
  const day = dayOf(barTime);
  if (interval === "1d") return dayStart(day);
  if (interval === "1w") return dayStart(addDays(day, -((weekdayOf(day) + 6) % 7)));
  const { year, month } = kstParts(barTime);
  return interval === "1mo" ? year * 100 + month : year;
}

/** 체결이 그 봉에 드는지. */
export function belongs(interval: Interval, barTime: number, tickTime: number): boolean {
  if (minutesOf(interval) !== null) return barEnd(interval, tickTime) === barTime;
  return periodKey(interval, barTime) === periodKey(interval, tickTime);
}
