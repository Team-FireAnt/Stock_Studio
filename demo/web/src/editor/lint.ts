import type { Diagnostic as LintProblem } from '@codemirror/lint';
import type { EditorState } from '@codemirror/state';
import type { EditorView } from '@codemirror/view';
import type { CompileOut, Diagnostic } from '../api/types';
import styles from './CodeEditor.module.css';
import { element } from './dom';
import type { Compiled } from './useCompile';

/** 컴파일러의 오류와 경고를 CodeMirror 의 밑줄로 바꾼다 */
export function underlines(result: CompileOut & Partial<Compiled>, state: EditorState): LintProblem[] {
  const size = state.doc.length;
  return result.diagnostics.map((d) => ({
    from: Math.min(d.span.start, size),
    to: Math.min(d.span.end, size),
    severity: d.severity,
    message: d.message,
    renderMessage: () => sentence(d),
    actions: state.readOnly ? [] : d.fixes.map((fix) => ({
      name: fix.label, apply: (view) => applyFix(view, fix.edits, result.source),
    })),
  }));
}

function sentence(d: Diagnostic): HTMLElement {
  const box = element('span', styles.problem, element('strong', undefined, d.message));
  if (d.hint) box.append(element('span', undefined, d.hint));
  for (const { message, span } of d.related) box.append(element('span', undefined, `${span.line}행: ${message}`));
  return box;
}

/** 고칠 위치는 컴파일한 코드를 기준으로 하므로, 그 사이에 글자가 바뀌었으면 새 결과를 기다린다 */
function applyFix(view: EditorView, edits: Diagnostic['fixes'][number]['edits'], source: string | undefined) {
  if (source !== undefined && view.state.doc.toString() !== source) return;
  const changes = edits.map(({ start, end, text }) => ({ from: start, to: end, insert: text }));
  view.dispatch({ changes, userEvent: 'input.fix' });
  view.focus();
}
