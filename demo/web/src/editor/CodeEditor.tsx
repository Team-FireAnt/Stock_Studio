import { acceptCompletion, closeBrackets, closeBracketsKeymap, completionKeymap } from '@codemirror/autocomplete';
import { defaultKeymap, history, historyKeymap, indentWithTab, isolateHistory } from '@codemirror/commands';
import { bracketMatching, indentOnInput, indentUnit, syntaxHighlighting } from '@codemirror/language';
import { lintKeymap, setDiagnostics } from '@codemirror/lint';
import { search, searchKeymap } from '@codemirror/search';
import { Annotation, Compartment, EditorState } from '@codemirror/state';
import {
  EditorView, highlightActiveLine, highlightActiveLineGutter, keymap, lineNumbers, placeholder,
} from '@codemirror/view';
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from 'react';
import { useApi } from '../api/client';
import type { CompileOut, Word } from '../api/types';
import styles from './CodeEditor.module.css';
import { colors } from './dom';
import { diff } from './edits';
import { wordHelp } from './help';
import { alchemy } from './language';
import { underlines } from './lint';
import { lineMarks, setChanged, setPointed } from './marks';
import type { Compiled } from './useCompile';

export interface CodeEditorHandle {
  /** 그 줄로 커서를 옮기고 바로 고칠 수 있게 한다 */
  goTo: (line: number) => void;
}

export interface CodeEditorProps {
  source: string;
  onChange?: (source: string) => void;
  /** 밑줄로 보여 줄 오류와 경고 */
  result?: (CompileOut & Partial<Compiled>) | null;
  /** 대화로 바뀐 줄 번호. 새 배열을 주면 다시 표시하고, 고치기 시작하면 옅어진다 */
  changedLines?: readonly number[];
  /** 밖에서 가리키는 줄. 칠하고 보이게만 하고 커서는 옮기지 않는다 */
  cursorLine?: number | null;
  /** 커서가 놓인 줄이 바뀔 때. 편집기를 떠나면 null */
  onCursorLine?: (line: number | null) => void;
  onSave?: () => void;
  readOnly?: boolean;
  ref?: Ref<CodeEditorHandle>;
}

const HOW_TO_LEAVE = 'Tab 키는 들여쓰기예요. 밖으로 나가려면 Esc를 누르고 Tab을 누르세요.';
/** 읽기만 할 때는 Tab 이 들여쓰기가 아니라 다음 칸으로 간다 */
const access = (readOnly: boolean) => [
  EditorState.readOnly.of(readOnly),
  EditorView.contentAttributes.of({ 'aria-label': readOnly ? '전략 코드' : `전략 코드. ${HOW_TO_LEAVE}` }),
];
/** 밖에서 바꿔 넣은 글자. 다시 밖으로 알리지 않는다 */
const fromOutside = Annotation.define<boolean>();

/** 검색 창처럼 CodeMirror 가 그리는 부분의 글자 */
const korean = EditorState.phrases.of({
  Find: '찾기', Replace: '바꾸기', next: '다음', previous: '이전', all: '모두', close: '닫기',
  'match case': '대소문자 구분', regexp: '정규식', 'by word': '낱말 단위', replace: '바꾸기', 'replace all': '모두 바꾸기',
  'current match': '지금 찾은 곳', 'on line': '줄', 'replaced match on line $': '$번째 줄을 바꿨어요',
  'replaced $ matches': '$곳을 바꿨어요', 'Go to line': '줄 번호로 가기', go: '가기',
  Completions: '이어 쓸 낱말', Diagnostics: '오류와 경고', 'No diagnostics': '오류가 없어요',
});

/**
 * Alchemy 코드 편집기. 글자의 주인은 밖의 source 이고, 카드나 AI 가 고친 것도 되돌리기 기록에 남는다.
 * 다른 전략을 열 때는 key 를 바꿔 새로 만든다. 그래야 되돌리기로 앞 전략의 코드가 돌아오지 않는다.
 */
export function CodeEditor({
  source, onChange, result, changedLines, cursorLine, onCursorLine, onSave, readOnly = false, ref,
}: CodeEditorProps) {
  const holder = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<EditorView | null>(null);
  const [slots] = useState(() => ({ help: new Compartment(), access: new Compartment() }));
  const words = useApi<Word[]>('/alchemy/dictionary').data;

  // 편집기는 한 번만 만들고, 부를 함수는 그때그때 최신 것을 쓴다
  const latest = useRef({ onChange, onCursorLine, onSave });
  useLayoutEffect(() => {
    latest.current = { onChange, onCursorLine, onSave };
  });
  /** 밖으로 알렸지만 아직 source 로 돌아오지 않은 글자들 */
  const sent = useRef<string[]>([]);
  const cursorAt = useRef<number | null>(null);

  useLayoutEffect(() => {
    const editor = new EditorView({
      parent: holder.current!,
      state: EditorState.create({
        doc: source,
        extensions: [
          lineMarks,
          lineNumbers(),
          highlightActiveLineGutter(),
          highlightActiveLine(),
          history(),
          alchemy,
          syntaxHighlighting(colors),
          indentUnit.of('    '),
          indentOnInput(),
          bracketMatching(),
          closeBrackets(),
          search({ top: true }),
          korean,
          placeholder('코드를 직접 쓰거나, 말로 부탁해 보세요.'),
          slots.help.of([]),
          slots.access.of(access(readOnly)),
          keymap.of([
            {
              key: 'Mod-s',
              run: () => {
                latest.current.onSave?.();
                return latest.current.onSave !== undefined;
              },
            },
            { key: 'Tab', run: acceptCompletion },
            ...closeBracketsKeymap,
            ...completionKeymap,
            ...searchKeymap,
            ...lintKeymap,
            ...historyKeymap,
            ...defaultKeymap,
            indentWithTab,
          ]),
          EditorView.updateListener.of((update) => {
            if (update.docChanged && !update.transactions.every((tr) => tr.annotation(fromOutside))) {
              const text = update.state.doc.toString();
              sent.current.push(text);
              latest.current.onChange?.(text);
            }
            const line = update.view.hasFocus ? update.state.doc.lineAt(update.state.selection.main.head).number : null;
            if (line !== cursorAt.current) {
              cursorAt.current = line;
              latest.current.onCursorLine?.(line);
            }
          }),
        ],
      }),
    });
    setView(editor);
    return () => editor.destroy();
    // source 와 readOnly 는 처음 값만 쓰고, 그 뒤에 바뀐 것은 아래에서 넣는다
  }, [slots]);

  useEffect(() => {
    if (!view) return;
    // CodeMirror 는 줄바꿈을 \n 하나로만 센다. 다른 줄바꿈이 섞여 있으면 모두가 같은 글자를 보게 먼저 고친다
    const text = source.replace(/\r\n?/g, '\n');
    const now = view.state.doc.toString();
    const echo = sent.current.indexOf(source);
    if (text === now) sent.current = [];
    else if (echo >= 0) sent.current.splice(0, echo + 1); // 내가 알린 글자가 늦게 돌아왔을 뿐이다. 그 사이에 친 글자를 지우지 않는다
    else {
      view.dispatch({
        changes: diff(now, text).map(({ start, end, text: insert }) => ({ from: start, to: end, insert })),
        annotations: [fromOutside.of(true), isolateHistory.of('full')],
      });
      sent.current = [];
    }
    if (text !== source) latest.current.onChange?.(text);
  }, [view, source]);

  useEffect(() => {
    if (!view || !result) return;
    // 지금 글자의 결과가 아니면 밑줄이 엉뚱한 곳에 그어진다. 곧 새 결과가 온다
    if (result.source !== undefined && result.source !== view.state.doc.toString()) return;
    view.dispatch(setDiagnostics(view.state, underlines(result, view.state)));
  }, [view, result]);

  useEffect(() => view?.dispatch({ effects: setChanged.of(changedLines ?? []) }), [view, changedLines]);
  useEffect(() => view?.dispatch({ effects: slots.access.reconfigure(access(readOnly)) }), [view, slots, readOnly]);
  useEffect(() => {
    if (words) view?.dispatch({ effects: slots.help.reconfigure(wordHelp(words)) });
  }, [view, slots, words]);

  useEffect(() => {
    if (!view) return;
    view.dispatch({ effects: setPointed.of(cursorLine ?? null) });
    if (cursorLine) reveal(view, cursorLine);
  }, [view, cursorLine]);

  useImperativeHandle(
    ref,
    () => ({
      goTo(line) {
        if (!view) return;
        const { from, text } = view.state.doc.line(Math.min(Math.max(1, line), view.state.doc.lines));
        const at = from + (text.length - text.trimStart().length);
        view.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: 'center' }) });
        view.focus();
      },
    }),
    [view],
  );

  return <div ref={holder} className={styles.editor} data-readonly={readOnly || undefined} />;
}

/** 줄이 안 보일 때만 편집기 안에서 스크롤한다. 카드에 마우스를 올렸다고 화면 전체가 움직이면 안 된다 */
function reveal(view: EditorView, line: number) {
  if (line > view.state.doc.lines) return;
  view.requestMeasure({
    read: () => {
      const block = view.lineBlockAt(view.state.doc.line(line).from);
      const { scrollTop, clientHeight } = view.scrollDOM;
      return block.top < scrollTop || block.bottom > scrollTop + clientHeight ? block.top - clientHeight / 2 : null;
    },
    write: (to) => {
      if (to !== null) view.scrollDOM.scrollTop = to;
    },
  });
}
