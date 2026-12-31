import { number, plainPercent, won } from "@/lib/format";
import type { Constitution, Limits } from "@/lib/types";

// 거래 헌법의 한도 다섯 가지(FE-MY-03).

export type LimitKey = keyof Limits;
export interface LimitRule {
  key: LimitKey; label: string; about: string; unit: string; min: number; max: number; digits?: number;
  /** 한 번 늘리고 줄이는 크기. */
  step: number;
}
export const RULES: LimitRule[] = [
  { key: "daily_buy", label: "하루 매수", about: "하루에 사는 금액의 합. 기다리는 매수 주문도 더해요.", unit: "원", min: 1, max: 1e12, step: 100_000 },
  { key: "daily_loss", label: "하루 손실", about: "오늘 손실이 여기에 닿으면 그날은 새로 살 수 없어요.", unit: "원", min: 1, max: 1e12, step: 10_000 },
  { key: "order_amount", label: "한 번 주문 금액", about: "주문 하나로 살 수 있는 금액.", unit: "원", min: 1, max: 1e12, step: 100_000 },
  { key: "stock_weight_pct", label: "종목 비중", about: "한 종목이 계좌에서 차지할 수 있는 몫.", unit: "%", min: 0.1, max: 100, digits: 1, step: 5 },
  { key: "repeat_seconds", label: "되풀이 주문 시간", about: "똑같은 매수를 다시 낼 때까지 기다리는 시간.", unit: "초", min: 0, max: 86_400, step: 10 },
];

export function limitText(key: LimitKey, value: number | null): string {
  if (value === null) return "한도 없음";
  if (key === "stock_weight_pct") return plainPercent(value, value % 1 ? 1 : 0);
  if (key === "repeat_seconds") return `${number(value)}초`;
  return won(value);
}

/** 지금 한도보다 더 많이 막는지. 되풀이 주문 시간은 길수록, 나머지는 작을수록 엄격하다. 서버도 같은 규칙으로 가른다. */
export function isStricter(key: LimitKey, next: number | null, now: number | null): boolean {
  if (next === null) return false;
  if (now === null) return true;
  return key === "repeat_seconds" ? next > now : next < now;
}

/** 이미 정해 둔 것. 다음 거래일에 바뀔 것은 그 값으로 본다. */
export const wantedLimits = (data: Constitution): Limits => ({ ...data.limits, ...data.pending?.limits });

/** 저장하면 바뀌는 것과 언제부터인지. */
export function changesOf(data: Constitution, draft: Limits): { key: LimitKey; to: number | null; when: "now" | "later" }[] {
  const wanted = wantedLimits(data);
  return RULES.filter(({ key }) => draft[key] !== wanted[key]).map(({ key }) => ({
    key, to: draft[key], when: draft[key] === data.limits[key] || isStricter(key, draft[key], data.limits[key]) ? "now" : "later",
  }));
}
