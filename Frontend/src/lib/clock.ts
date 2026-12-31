import { createStore } from "./store";
import type { MarketState } from "./types";

// 화면은 자기 컴퓨터의 시각을 믿지 않고 서버의 시각에 맞춘다(FE-SHELL-09).

const KST = 9 * 3600;
let offset = 0; // 서버 시각 - 이 컴퓨터의 시각(초)
let known = false;

export const marketState = createStore<MarketState | null>(null);

/** 서버가 준 `t`로 맞춘다. 전해지는 데 걸린 시간만큼 늦으므로 가장 이른 것을 쓴다. */
export function syncClock(serverTime: number): void {
  const now = Date.now() / 1000;
  const measured = serverTime - now;
  // 1초보다 많이 어긋나면 서버가 다시 켜졌거나 시험 시각을 바꾼 것이다.
  if (!known || Math.abs(measured - offset) > 3 || measured > offset) offset = measured;
  known = true;
}

export function serverNow(): number {
  return Date.now() / 1000 + offset;
}

export interface KstParts {
  year: number; month: number; day: number; weekday: number; hour: number; minute: number; second: number;
}

export function kstParts(t: number): KstParts {
  const date = new Date((t + KST) * 1000);
  return {
    year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate(), weekday: date.getUTCDay(),
    hour: date.getUTCHours(), minute: date.getUTCMinutes(), second: date.getUTCSeconds(),
  };
}

const two = (value: number) => String(value).padStart(2, "0");

/** "2026-12-30" */
export function dayOf(t: number): string {
  const { year, month, day } = kstParts(t);
  return `${year}-${two(month)}-${two(day)}`;
}

/** 관계 API가 시각을 적는 글자. "2026-12-30T10:00:00+09:00" */
export const isoOf = (t: number): string => `${dayOf(t)}T${timeLabel(t, true)}+09:00`;
export const secondsOf = (moment: string): number => Date.parse(moment) / 1000;

/** 그날 0시(한국 시각)의 초. */
export function dayStart(day: string): number {
  return Date.parse(`${day}T00:00:00Z`) / 1000 - KST;
}

export function at(day: string, hour: number, minute = 0): number {
  return dayStart(day) + hour * 3600 + minute * 60;
}

export function addDays(day: string, count: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + count * 86_400_000).toISOString().slice(0, 10);
}

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];

export function weekdayOf(day: string): number {
  return new Date(`${day}T00:00:00Z`).getUTCDay();
}

/** "12월 30일 (수)" */
export function dayLabel(day: string, withYear = false): string {
  const [year, month, date] = day.split("-").map(Number);
  const label = `${month}월 ${date}일 (${WEEKDAYS[weekdayOf(day)]})`;
  return withYear ? `${year}년 ${label}` : label;
}

/** "12-30" */
export function shortDay(day: string): string {
  return day.slice(5);
}

/** "12-23 (수)" */
export const shortDayName = (day: string): string => `${shortDay(day)} (${WEEKDAYS[weekdayOf(day)]})`;

/** "09:31" */
export function timeLabel(t: number, seconds = false): string {
  const { hour, minute, second } = kstParts(t);
  return seconds ? `${two(hour)}:${two(minute)}:${two(second)}` : `${two(hour)}:${two(minute)}`;
}

/** "12-30 09:31" */
export function momentLabel(t: number, seconds = false): string {
  return `${shortDay(dayOf(t))} ${timeLabel(t, seconds)}`;
}

/** "3분 전", "어제 14:02", "12월 3일" */
export function agoLabel(t: number, now = serverNow()): string {
  const gap = now - t;
  if (gap < 60) return "방금";
  if (gap < 3600) return `${Math.floor(gap / 60)}분 전`;
  const today = dayOf(now);
  const day = dayOf(t);
  if (day === today) return `${Math.floor(gap / 3600)}시간 전`;
  if (day === addDays(today, -1)) return `어제 ${timeLabel(t)}`;
  const { year, month, day: date } = kstParts(t);
  return year === kstParts(now).year ? `${month}월 ${date}일 ${timeLabel(t)}` : `${year}년 ${month}월 ${date}일`;
}

/** 모의 주문을 받는 시간인지(FE-ACCT-09). */
export function takesOrders(state: MarketState | null): boolean {
  return state !== null && state.session !== "closed";
}

export function sessionSentence(state: MarketState | null): string {
  if (!state) return "";
  if (state.holiday) return `쉬는 날이에요(${state.holiday}). 마지막 거래일 시세예요`;
  if (!state.is_today) return "아직 장이 열리지 않았어요. 마지막 거래일 시세예요";
  if (state.session === "pre") return "장 시작 전 거래 중이에요. 정규장은 9시에 열려요";
  if (state.session === "regular") return "지금 정규장이 열려 있어요";
  if (state.session === "after") return "오늘 정규장은 끝났어요. 장 마감 뒤 거래는 20시까지예요";
  return "오늘 장은 모두 끝났어요";
}
