import type { BarRow, CheckResult, Evaluated, RelationSpan, StrategyOrder } from "@/lib/types";

// Alchemy/browser/alchemy.js가 주는 것의 모양(docs/interfaces.md 5장).

export interface VmBars { code: string; interval: string; columns: string[]; rows: BarRow[] }
export interface EvaluateRequest {
  source: string;
  code: string;
  bars: VmBars[]; // [계산할 종목, 기준 종목]
  relations?: RelationSpan[] | null;
  position?: { shares: number; avg_entry_price: number | null } | null;
  orders?: StrategyOrder[] | null;
}
export interface Alchemy {
  check(source: string): CheckResult;
  evaluate(request: EvaluateRequest): Evaluated;
  open(request: EvaluateRequest): { session: number; result: Evaluated };
  push(session: number, bars: VmBars[]): Evaluated;
  peek(session: number, bars: VmBars[]): Evaluated;
  close(session: number): void;
}

export interface VmMethods {
  check: { args: [source: string]; result: CheckResult };
  evaluate: { args: [request: EvaluateRequest]; result: Evaluated };
  open: { args: [request: EvaluateRequest]; result: { session: number; result: Evaluated } };
  push: { args: [session: number, bars: VmBars[]]; result: Evaluated };
  peek: { args: [session: number, bars: VmBars[]]; result: Evaluated };
  close: { args: [session: number]; result: void };
}
export type VmMethod = keyof VmMethods;
export interface VmCall { id: number; method: VmMethod; args: unknown[] }
export type VmAnswer = { id: number; ok: true; result: unknown } | { id: number; ok: false; message: string };
