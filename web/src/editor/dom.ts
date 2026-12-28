import { highlightTree, tagHighlighter } from '@lezer/highlight';
import styles from './CodeEditor.module.css';
import { alchemy, kinds } from './language';

type Tags = HTMLElementTagNameMap;
/** CodeMirror 안의 도움말은 React 밖에 있어서 DOM 을 직접 만든다 */
export function element<K extends keyof Tags>(tag: K, className?: string, ...children: (Node | string)[]): Tags[K] {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.append(...children);
  return el;
}

/** 낱말의 종류마다 CodeEditor.module.css 의 색 */
export const colors = tagHighlighter(Object.entries(kinds).map(([name, tag]) => ({ tag, class: styles[name]! })));

/** 편집기와 같은 색을 입힌 짧은 코드 */
export function painted(code: string): HTMLElement {
  const out = element('code', styles.code);
  let at = 0;
  highlightTree(alchemy.parser.parse(code), colors, (from, to, className) => {
    out.append(code.slice(at, from), element('span', className, code.slice(from, to)));
    at = to;
  });
  out.append(code.slice(at));
  return out;
}
