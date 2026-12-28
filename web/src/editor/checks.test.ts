import { expect, it } from 'vitest';
import type { Check, CompileOut, Diagnostic } from '../api/types';
import { checked } from './checks';

const at = { start: 0, end: 1, line: 1, col: 1, end_line: 1, end_col: 2 };
const problem = (code: string, check: Diagnostic['check']): Diagnostic => ({
  code, severity: check ? 'error' : 'warning', message: '', hint: '', span: at, fixes: [], related: [], check,
});
const check = (id: Check['id'], ok: boolean | null): Check => ({ id, label: id, ok, detail: '' });

it('오류를 걸린 검사에 붙이고 경고는 따로 둔다', () => {
  const result: CompileOut = {
    ok: false, name: '', interval: 1, cards: [], watches: [], symbols: [], listing: '',
    checks: [check('syntax', true), check('stock', false), check('type', false), check('future', null)],
    diagnostics: [
      problem('E_GRAPH', 'stock'), problem('W_NEVER_TRUE', null), problem('E_UNSUPPORTED', 'type'), problem('E_STOCK', 'stock'),
    ],
  };
  const found = checked(result);
  expect(found.checks.map((c) => [c.check.id, c.problems.map((d) => d.code)])).toEqual([
    ['syntax', []], ['stock', ['E_GRAPH', 'E_STOCK']], ['type', ['E_UNSUPPORTED']], ['future', []],
  ]);
  expect(found.warnings.map((d) => d.code)).toEqual(['W_NEVER_TRUE']);
});
