import type { TextEdit } from '../api/types';

/**
 * 코드 글자를 고치는 계산. 카드와 코드 편집기가 같은 글자를 고치므로 위치를 다루는 일을 여기 모았다.
 * 위치는 모두 UTF-16 단위다. 자바스크립트 문자열, CodeMirror, 서버의 Span 이 같은 단위를 쓴다.
 */

/**
 * 여러 편집을 한 번에 적용한다. 위치는 모두 고치기 전 글자를 기준으로 하므로 주는 순서는 상관없다.
 * 같은 자리에 끼워 넣는 편집이 여럿일 때만 준 순서대로 놓인다. 서버와 CodeMirror 도 그렇게 한다.
 * 겹치는 편집은 어느 쪽을 따라야 할지 알 수 없어서 받지 않는다.
 */
export function applyEdits(source: string, edits: readonly TextEdit[]): string {
  let out = '';
  let at = 0;
  for (const { start, end, text } of [...edits].sort((a, b) => a.start - b.start || a.end - b.end)) {
    if (start < 0 || end < start || end > source.length) throw new RangeError(`코드 밖을 고치려고 했다: ${start}~${end}`);
    if (start < at) throw new RangeError(`겹치는 편집이 있다: ${start}~${end}`);
    out += source.slice(at, start) + text;
    at = end;
  }
  return out + source.slice(at);
}

/**
 * a 를 b 로 바꾸는 작은 편집들. 같은 줄은 그대로 두고, 바뀐 줄 안에서도 같은 낱말은 건드리지 않는다.
 * 밖에서 코드를 통째로 바꿔 넣어도 커서와 줄 표시가 제자리에 남고, 카드의 값이 어디로 옮겨 갔는지 알 수 있다.
 */
export const diff = (a: string, b: string): TextEdit[] =>
  compare(split(a, LINES), split(b, LINES), 0, (at, old, now) =>
    compare(split(old, WORDS), split(now, WORDS), at, trim),
  );

// 이어 붙이면 처음과 같아지도록 빠짐없이 자른다
const LINES = /[^\n]*\n|[^\n]+$/g;
const WORDS = /[\p{L}\p{N}_]+|\s+|[^]/gu;
const split = (text: string, unit: RegExp) => text.match(unit) ?? [];

/** at 에 있는 old 를 now 로 바꾸는 편집들을 만드는 함수 */
type Refine = (at: number, old: string, now: string) => TextEdit[];

/** 두 목록에서 달라진 곳마다 refine 이 만든 편집을 모은다. at 은 a 가 시작하는 자리다 */
function compare(a: string[], b: string[], at: number, refine: Refine): TextEdit[] {
  let head = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) head++;
  let tail = 0;
  while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;

  const same = common(a.slice(head, a.length - tail), b.slice(head, b.length - tail))
    .map(([i, j]) => [i + head, j + head] as const);
  const edits: TextEdit[] = [];
  let i = head;
  let j = head;
  at += a.slice(0, head).join('').length;
  // 마지막에 끝을 하나 더 넣어, 남은 조각도 같은 방법으로 처리한다
  for (const [x, y] of [...same, [a.length - tail, b.length - tail] as const]) {
    const old = a.slice(i, x).join('');
    const now = b.slice(j, y).join('');
    if (old !== now) edits.push(...refine(at, old, now));
    at += old.length + (a[x]?.length ?? 0);
    i = x + 1;
    j = y + 1;
  }
  return edits;
}

/** 이보다 큰 표는 만들지 않는다. 긴 코드가 통째로 바뀌었을 때이고, 그때는 낱말을 맞춰 볼 뜻이 없다 */
const MAX_CELLS = 1_000_000;

/** 두 목록에 같은 순서로 들어 있는 가장 긴 조각들의 [a 번호, b 번호] */
function common(a: string[], b: string[]): [number, number][] {
  if (a.length * b.length > MAX_CELLS) return [];
  const w = b.length + 1;
  // best[i * w + j] = a[i:] 와 b[j:] 에 함께 있는 조각 수
  const best = new Uint32Array((a.length + 1) * w);
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      best[i * w + j] =
        a[i] === b[j] ? best[(i + 1) * w + j + 1]! + 1 : Math.max(best[(i + 1) * w + j]!, best[i * w + j + 1]!);
  const out: [number, number][] = [];
  for (let i = 0, j = 0; i < a.length && j < b.length; ) {
    if (a[i] === b[j]) out.push([i++, j++]);
    else if (best[(i + 1) * w + j]! >= best[i * w + j + 1]!) i++;
    else j++;
  }
  return out;
}

/** 앞뒤의 같은 글자를 뺀 편집 하나 */
function trim(at: number, old: string, now: string): [TextEdit] {
  const most = Math.min(old.length, now.length);
  let head = 0;
  while (head < most && old[head] === now[head]) head++;
  let tail = 0;
  while (tail < most - head && old[old.length - 1 - tail] === now[now.length - 1 - tail]) tail++;
  return [{ start: at + head, end: at + old.length - tail, text: now.slice(head, now.length - tail) }];
}

export interface Range {
  start: number;
  end: number;
}

/**
 * 고치기 전의 자리가 고친 뒤 어디인지. 자리 안쪽이나 바로 옆에 글자가 더해졌으면 그만큼 넓어진다.
 * 자리의 경계가 지워져 알 수 없으면 null 이다.
 */
export function moveRange(range: Range, edits: readonly TextEdit[]): Range | null {
  let { start, end } = range;
  for (const e of edits) {
    const grow = e.text.length - (e.end - e.start);
    if (e.end < range.start) {
      start += grow;
      end += grow;
    } else if (e.start <= range.end) {
      if (e.start < range.start || e.end > range.end) return null;
      end += grow;
    }
  }
  return { start, end };
}
