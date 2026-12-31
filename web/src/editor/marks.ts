import { MapMode, StateEffect, StateField, type EditorState, type Extension } from '@codemirror/state';
import { Decoration, EditorView, gutter, GutterMarker } from '@codemirror/view';
import styles from './CodeEditor.module.css';

/** 편집기의 줄 표시 두 가지: 대화로 바뀐 줄, 카드가 가리키는 줄 */

export const setChanged = StateEffect.define<readonly number[]>();
export const setPointed = StateEffect.define<number | null>();

/** 줄 번호들 → 그 줄이 시작하는 위치들. 코드에 없는 줄은 뺀다 */
const starts = ({ doc }: EditorState, lines: readonly number[]) =>
  [...new Set(lines)].filter((n) => n >= 1 && n <= doc.lines).sort((a, b) => a - b).map((n) => doc.line(n).from);

/** 위치들이 있는 줄을 색칠한다 */
function paint(state: EditorState, at: readonly number[], className: string) {
  const line = Decoration.line({ class: className });
  return Decoration.set([...new Set(at.map((p) => state.doc.lineAt(p).from))].map((p) => line.range(p)));
}

interface Changed {
  at: readonly number[];
  /** 바뀐 뒤 아직 아무것도 고치지 않았는지. 고치기 시작하면 표시가 옅어진다 */
  fresh: boolean;
}
const changed = StateField.define<Changed>({
  create: () => ({ at: [], fresh: false }),
  update(value, tr) {
    for (const e of tr.effects) if (e.is(setChanged)) return { at: starts(tr.state, e.value), fresh: true };
    if (!tr.docChanged || !value.at.length) return value;
    const at = value.at.map((p) => tr.changes.mapPos(p, 1, MapMode.TrackDel)).filter((p) => p !== null);
    return { at, fresh: false };
  },
  provide: (field) =>
    EditorView.decorations.compute([field], (state) => {
      const { at, fresh } = state.field(field);
      return fresh ? paint(state, at, styles.changedLine!) : Decoration.none;
    }),
});

class ChangedMarker extends GutterMarker {
  constructor(readonly fresh: boolean) {
    super();
  }
  override eq(other: ChangedMarker) {
    return other.fresh === this.fresh;
  }
  override toDOM() {
    const mark = document.createElement('span');
    mark.textContent = '+';
    mark.title = '대화로 바뀐 줄';
    mark.className = this.fresh ? styles.changedMark! : `${styles.changedMark} ${styles.old}`;
    return mark;
  }
}
const markers = { fresh: new ChangedMarker(true), old: new ChangedMarker(false) };

const changedGutter = gutter({
  class: styles.changedGutter,
  lineMarker(view, line) {
    const { at, fresh } = view.state.field(changed);
    return at.some((p) => p >= line.from && p <= line.to) ? (fresh ? markers.fresh : markers.old) : null;
  },
  lineMarkerChange: (update) => update.startState.field(changed) !== update.state.field(changed),
});

const pointed = StateField.define<number | null>({
  create: () => null,
  update(value, tr) {
    for (const e of tr.effects)
      if (e.is(setPointed)) return e.value === null ? null : (starts(tr.state, [e.value])[0] ?? null);
    return value === null ? null : tr.changes.mapPos(value, 1);
  },
  provide: (field) =>
    EditorView.decorations.compute([field], (state) => {
      const at = state.field(field);
      return at === null ? Decoration.none : paint(state, [at], styles.pointedLine!);
    }),
});

/** 바뀐 줄의 + 표시는 줄 번호 왼쪽에 놓이므로 lineNumbers() 보다 먼저 넣는다 */
export const lineMarks: Extension = [changed, changedGutter, pointed];
