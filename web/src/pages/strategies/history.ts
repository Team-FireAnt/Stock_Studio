/** 되돌리고 다시 할 수 있는 글자. 카드, 코드 편집기, AI 가 고친 것이 모두 한 줄로 쌓인다 */
export interface History {
  past: readonly string[];
  now: string;
  future: readonly string[];
  /** 마지막으로 글자를 친 때(ms) */
  typedAt: number;
}

/** 이보다 짧게 쉬며 이어서 친 글자는 한 단계로 묶는다 */
const TOGETHER_MS = 1_000;
const MOST = 200;

export const begin = (now: string): History => ({ past: [], now, future: [], typedAt: -Infinity });

/** typing 은 한 글자씩 치는 중인지. 카드나 버튼으로 고친 것은 하나하나가 한 단계다 */
export function change(h: History, next: string, typing: boolean, at: number): History {
  if (next === h.now) return h;
  // 편집기는 자기 되돌리기를 따로 갖고 있다. 거기서 되돌린 것도 여기서 되돌린 것과 같게 본다
  if (next === h.past.at(-1)) return undo(h);
  if (next === h.future[0]) return redo(h);
  const joined = typing && at - h.typedAt < TOGETHER_MS;
  return {
    past: joined ? h.past : [...h.past, h.now].slice(-MOST),
    now: next,
    future: [],
    typedAt: typing ? at : -Infinity,
  };
}

export function undo(h: History): History {
  const before = h.past.at(-1);
  if (before === undefined) return h;
  return { past: h.past.slice(0, -1), now: before, future: [h.now, ...h.future], typedAt: -Infinity };
}

export function redo(h: History): History {
  const after = h.future[0];
  if (after === undefined) return h;
  return { past: [...h.past, h.now], now: after, future: h.future.slice(1), typedAt: -Infinity };
}
