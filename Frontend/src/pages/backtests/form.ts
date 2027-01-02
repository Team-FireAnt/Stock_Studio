import { createSavedStore } from "@/lib/store";
import type { BacktestRequest, Strategy } from "@/lib/types";
import type { Checked } from "@/strategy/useCheck";
import { checkSource } from "@/vm/client";

// 백테스트의 설정 칸(FE-BT-01).

export const CODE_LIMIT = 20;
export const PERIODS = [5, 10, 20];
export interface BacktestForm {
  strategyId: number | null;
  codes: string[];
  from: string | null;
  to: string | null;
  cash: number | null;
  fee: number | null;
  tax: number | null;
}
export const EMPTY_FORM: BacktestForm = { strategyId: null, codes: [], from: null, to: null, cash: 10_000_000, fee: 0.015, tax: 0.2 };
export const savedForm = createSavedStore<BacktestForm>("backtest:form", EMPTY_FORM);

export const formOf = (request: BacktestRequest): BacktestForm => ({
  strategyId: request.strategy_id, codes: request.codes, from: request.from, to: request.to, cash: request.cash, fee: request.fee_pct, tax: request.tax_pct,
});

/** 처음 골라 둘 전략. 위에서부터 돌릴 수 있는 매매 전략을 찾고, 없으면 맨 위의 것이다. */
export async function firstChoice(strategies: Strategy[]): Promise<number | null> {
  for (const strategy of strategies.slice(0, 20)) {
    const check = await checkSource(strategy.source).catch(() => null);
    if (check?.ok && check.kind === "trade") return strategy.id;
  }
  return strategies[0]?.id ?? null;
}

/** 시세가 있는 날 가운데 마지막 `count`거래일. */
export function lastPeriod(days: string[], count: number): { from: string; to: string } | null {
  if (days.length === 0) return null;
  return { from: days[Math.max(0, days.length - count)], to: days[days.length - 1] };
}

export const daysBetween = (days: string[], from: string | null, to: string | null): string[] => (from && to ? days.filter((day) => day >= from && day <= to) : []);

/** 돌릴 수 없는 까닭. 돌릴 수 있으면 null. */
export function formProblem(form: BacktestForm, { check, problem }: Checked, days: string[], source: string | null): string | null {
  if (source === null) return "백테스트할 전략을 골라 주세요.";
  if (!check) return problem ?? "코드를 검사하고 있어요.";
  if (!check.ok) return "코드에 틀린 곳이 있어요. 전략을 열어 고쳐 주세요.";
  if (check.kind === "chart") return "매매 규칙이 없는 차트 전략이라 백테스트는 못 해요.";
  if (form.codes.length === 0) return "거래 대상 종목을 하나 이상 골라 주세요.";
  if (!form.from || !form.to || daysBetween(days, form.from, form.to).length === 0) return "시세가 있는 기간을 골라 주세요.";
  if (!form.cash || form.cash <= 0) return "시작 금액을 적어 주세요.";
  if (form.fee === null || form.tax === null) return "수수료와 세금을 적어 주세요. 없으면 0이에요.";
  return null;
}
