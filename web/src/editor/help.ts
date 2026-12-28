import {
  autocompletion, snippetCompletion, type Completion, type CompletionContext, type CompletionResult,
} from '@codemirror/autocomplete';
import { syntaxTree } from '@codemirror/language';
import type { EditorState, Extension } from '@codemirror/state';
import { hoverTooltip } from '@codemirror/view';
import type { Word } from '../api/types';
import styles from './CodeEditor.module.css';
import { element, painted } from './dom';

/** 서버의 낱말 사전으로 만드는 자동완성과 설명 */

const KINDS: Record<Word['kind'], string> = {
  field: '값', function: '함수', action: '주문·차트', keyword: '문법', object: '대상', param: '인자', color: '색',
};
const NAME = /[\p{XID_Start}_]\p{XID_Continue}*/u;

/** 글자나 주석 안인지. 거기서는 낱말이 뜻을 갖지 않는다 */
function insideText(state: EditorState, pos: number, side: -1 | 1): boolean {
  const { name } = syntaxTree(state).resolveInner(pos, side);
  return name === 'string' || name === 'comment';
}

/** 점 앞에 무엇을 쓰는지 알려 주는 signature. "position(종목).quantity" → position, quantity */
const DOTTED = /^([\p{L}_]+)(?:\([^()]*\))?\.([\p{L}_]+)$/u;
const owner = (w: Word) => DOTTED.exec(w.signature)?.[1];
/** 점 뒤에 쓰는 이름. "stock.ticker" → "ticker" */
const tail = (name: string) => name.slice(name.lastIndexOf('.') + 1);
const isGuard = (w: Word) => w.kind === 'param' && w.signature.startsWith('guard ');
/** 문장의 첫머리에만 오는 낱말 */
const STARTERS = new Set(['on', 'signal', 'strategy', 'guard', 'fn', 'if']);
const isStarter = (w: Word) => w.kind === 'action' || (w.kind === 'keyword' && STARTERS.has(w.name));

/** 커서 앞의 글자로 보아 이 자리에 올 수 있는 낱말만 남긴다 */
export function fitting(words: readonly Word[], before: string): Word[] {
  const fields = words.filter((w) => w.kind === 'field');
  if (/\.\s*$/.test(before)) {
    const head = /([\p{XID_Start}_]\p{XID_Continue}*)\s*(?:\((?:"[^"]*"|[^()"])*\))?\s*\.\s*$/u.exec(before)?.[1];
    if (!head) return []; // 3. 같은 숫자
    // position( ). 이나 kospi. 뒤에는 정해진 값만 온다. 그 밖의 이름은 종목이다
    const own = head === 'stock' ? [] : words.filter((w) => owner(w) === head).map((w) => tail(w.signature));
    if (own.length) return fields.filter((w) => own.includes(tail(w.name)));
    return fields.filter((w) => ['종목', 'stock', undefined].includes(owner(w)));
  }
  const arg = /([a-z_]+)\s*=\s*$/.exec(before)?.[1];
  if (arg === 'color') return words.filter((w) => w.kind === 'color');
  if (arg === 'by') return fields.filter((w) => !owner(w));
  if (arg === 'if_unfilled') return [];
  if (/\bguard\s+$/.test(before)) return words.filter(isGuard);
  const isFirst = /(?:^|\{)\s*$/.test(before);
  const isArgument = /(?:^|[(,])\s*$/.test(before); // 괄호 안에서 줄을 바꿨으면 줄의 첫머리도 인자 자리다
  return words.filter((w) => {
    if (w.kind === 'color' || isGuard(w)) return false;
    if (isStarter(w)) return isFirst;
    if (w.kind === 'param') return isArgument;
    // 점 뒤에만 오는 값은 뺀다. stock.ticker 처럼 이름에 앞의 것까지 들어 있으면 통째로 넣을 수 있다
    return w.kind !== 'field' || !owner(w) || w.name.includes('.');
  });
}

/** 이름 = 식, signal 이름 = 식 */
const ASSIGNED = /^[ \t]*(signal[ \t]+)?([\p{XID_Start}_]\p{XID_Continue}*)[ \t]*=(?!=)[ \t]*([^\n]*)/gmu;
/** fn 이름(인자들) */
const DEFINED = /^[ \t]*fn[ \t]+([\p{XID_Start}_]\p{XID_Continue}*)[ \t]*(\([^)]*\))/gmu;

/** 코드가 만든 이름과 그 내용. 신호의 이름은 차트 문장에서만 다시 쓸 수 있다 */
export function ownNames(code: string, inChart: boolean): { name: string; body: string }[] {
  const found = new Map<string, string>();
  for (const [, signal, name, body] of code.matchAll(ASSIGNED)) if (!signal || inChart) found.set(name!, body!);
  for (const [, name, inputs] of code.matchAll(DEFINED)) found.set(name!, inputs!);
  return [...found].map(([name, body]) => ({ name, body }));
}

function toCompletion(word: Word, label: string): Completion {
  const option: Completion = { label, detail: word.doc, type: word.kind, info: () => explain(word) };
  if (word.kind === 'field') return option;
  if (word.snippet.includes('${')) return snippetCompletion(word.snippet, option);
  return { ...option, apply: word.snippet || label };
}

export function complete(words: readonly Word[]) {
  return (cx: CompletionContext): CompletionResult | null => {
    const { state, pos } = cx;
    if (insideText(state, pos, -1)) return null;
    const from = cx.matchBefore(NAME)?.from ?? pos;
    const line = state.doc.lineAt(pos).from;
    const before = state.sliceDoc(line, from);
    const dotted = /\.\s*$/.test(before);
    const waiting = dotted || /\b(?:(?:color|by)\s*=\s*|guard\s+)$/.test(before);
    if (from === pos && !cx.explicit && !waiting) return null;
    const options = fitting(words, before).map((w) => toCompletion(w, dotted ? tail(w.name) : w.name));
    if (!waiting) {
      const inChart = /\b(?:plot|highlight|mark|alert)\s*\(/.test(before);
      // 윗줄에서 만든 이름을 먼저 보여 준다. 만들기 전에는 쓸 수 없다
      for (const { name, body } of ownNames(state.sliceDoc(0, line), inChart))
        options.push({ label: name, detail: body, type: 'mine', boost: 10 });
    }
    return { from, options, validFor: /^\p{XID_Continue}*$/u };
  };
}

interface WordHere {
  word: Word;
  from: number;
  to: number;
}
/** 마우스를 올린 낱말 */
export function wordAt(words: readonly Word[], state: EditorState, pos: number, side: -1 | 1): WordHere | null {
  if (insideText(state, pos, side)) return null;
  const line = state.doc.lineAt(pos);
  for (const m of line.text.matchAll(new RegExp(NAME, 'gu'))) {
    const from = line.from + m.index;
    const to = from + m[0].length;
    if (pos < from || pos > to || (pos === from && side < 0) || (pos === to && side > 0)) continue;
    const before = line.text.slice(0, m.index);
    const found = fitting(words, before).filter((w) => (/\.\s*$/.test(before) ? tail(w.name) : w.name) === m[0]);
    // stock("…") 의 stock 과 stock.close 의 stock 은 다른 낱말이다
    const calls = /^\s*\(/.test(line.text.slice(to - line.from));
    const word = found.find((w) => (w.kind === 'function') === calls) ?? found[0];
    return word ? { word, from, to } : null;
  }
  return null;
}

/** 낱말 하나의 설명: 쓰는 모양, 뜻, 돌려주는 값, 예 */
function explain(word: Word): HTMLElement {
  const signature = element('div', styles.signature, painted(word.signature));
  const facts = element('div', styles.facts, element('span', undefined, KINDS[word.kind]));
  if (word.type) facts.append(element('span', undefined, word.type));
  if (!word.v0) facts.append(element('span', undefined, '처음 명세(v0)에는 없던 문법'));
  const box = element('div', styles.help, signature, element('p', undefined, word.doc), facts);
  if (word.example && word.example !== word.signature)
    box.append(element('div', styles.example, painted(word.example)));
  return box;
}

/** 목록의 오른쪽 끝에 붙는 낱말의 종류 */
const kindOf = ({ type }: Completion) =>
  element('span', styles.kind, type === 'mine' ? '내 이름' : KINDS[type as Word['kind']]);

export function wordHelp(words: readonly Word[]): Extension {
  return [
    autocompletion({
      override: [complete(words)],
      compareCompletions: () => 0, // 사전에 적힌 순서대로. 자주 쓰는 것이 앞에 있다
      icons: false,
      addToOptions: [{ position: 90, render: kindOf }],
    }),
    hoverTooltip((view, pos, side) => {
      const found = wordAt(words, view.state, pos, side);
      return found && { pos: found.from, end: found.to, above: true, create: () => ({ dom: explain(found.word) }) };
    }),
  ];
}
