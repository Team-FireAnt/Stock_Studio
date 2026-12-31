import { useEffect, useState } from "react";
import type { CheckResult } from "@/lib/types";
import { checkSource } from "@/vm/client";

export interface Checked {
  check: CheckResult | null;
  /** 검사하는 프로그램을 불러오지 못한 까닭. 코드가 틀린 것과 다르다. */
  problem: string | null;
}
const CHECKING: Checked = { check: null, problem: null };

/** 코드의 검사 결과. 검사하는 동안에는 둘 다 null이다. */
export function useCheckState(source: string | null): Checked {
  const [state, setState] = useState<Checked & { source: string | null }>({ source: null, ...CHECKING });
  useEffect(() => {
    if (source === null) return;
    let alive = true;
    const finish = (found: Partial<Checked>) => alive && setState({ source, ...CHECKING, ...found });
    checkSource(source).then((check) => finish({ check }), (error: unknown) => finish({ problem: checkFailure(error) }));
    return () => {
      alive = false;
    };
  }, [source]);
  return state.source === source ? state : CHECKING;
}

export const useCheck = (source: string | null): CheckResult | null => useCheckState(source).check;

export const checkFailure = (error: unknown): string => `코드를 검사하지 못했어요. ${error instanceof Error ? error.message : "화면을 새로 고쳐 주세요."}`;
