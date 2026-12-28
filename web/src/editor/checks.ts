import type { Check, CompileOut, Diagnostic } from '../api/types';

export interface Checked {
  check: Check;
  problems: Diagnostic[];
}

/** 검사마다 걸린 오류를 붙인다. 경고는 검사를 막지 않으므로 따로 준다 */
export function checked({ checks, diagnostics }: CompileOut): { checks: Checked[]; warnings: Diagnostic[] } {
  return {
    checks: checks.map((check) => ({ check, problems: diagnostics.filter((d) => d.check === check.id) })),
    warnings: diagnostics.filter((d) => d.severity === 'warning'),
  };
}
