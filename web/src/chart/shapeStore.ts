import type { Shape } from './shapes';

/** 종목마다 그린 것을 이 브라우저에 기억한다. 같은 종목의 차트가 여럿이면 한쪽에서 그린 것이 바로 다른 쪽에도 보인다. */
const KEY = 'stock-studio.shapes.';
/** 되돌릴 수 있는 횟수 */
const HISTORY = 50;

interface Entry {
  shapes: readonly Shape[];
  past: (readonly Shape[])[];
  listeners: Set<() => void>;
}
const entries = new Map<string, Entry>();

const isAnchor = (v: unknown): boolean => {
  const a = v as { t?: unknown; price?: unknown } | null;
  return Number.isFinite(a?.t) && Number.isFinite(a?.price);
};
function isShape(v: unknown): v is Shape {
  const s = v as Partial<Record<'id' | 'kind' | 'a' | 'b' | 'text', unknown>> | null;
  if (typeof s?.id !== 'string' || !isAnchor(s.a)) return false;
  if (s.kind === 'text') return typeof s.text === 'string';
  return s.kind === 'hline' || ((s.kind === 'trend' || s.kind === 'rect') && isAnchor(s.b));
}

function read(symbol: string): Shape[] {
  try {
    const list: unknown = JSON.parse(localStorage.getItem(KEY + symbol) ?? '[]');
    return Array.isArray(list) ? list.filter(isShape) : [];
  } catch {
    console.warn(`${symbol} 차트에 저장된 그림을 읽지 못해 빈 차트로 시작한다.`);
    return [];
  }
}

function entry(symbol: string): Entry {
  let e = entries.get(symbol);
  if (!e) entries.set(symbol, (e = { shapes: read(symbol), past: [], listeners: new Set() }));
  return e;
}

function put(symbol: string, e: Entry, shapes: readonly Shape[]) {
  e.shapes = shapes;
  try {
    if (shapes.length) localStorage.setItem(KEY + symbol, JSON.stringify(shapes));
    else localStorage.removeItem(KEY + symbol);
  } catch {
    console.warn('그림을 저장하지 못했다. 브라우저의 저장 공간이 가득 찼거나 막혀 있다. 이 화면을 닫을 때까지만 보인다.');
  }
  e.listeners.forEach((f) => f());
}

/** 다른 탭에서 그린 것을 따라간다. 모르고 있으면 다음에 저장할 때 그쪽에서 그린 것을 지우게 된다. */
if (typeof window !== 'undefined') {
  window.addEventListener('storage', ({ key }) => {
    const symbol = key?.startsWith(KEY) ? key.slice(KEY.length) : '';
    const e = entries.get(symbol);
    if (!e) return;
    e.shapes = read(symbol);
    e.past = []; // 되돌리면 다른 탭에서 그린 것까지 사라진다
    e.listeners.forEach((f) => f());
  });
}

export const shapeStore = {
  get: (symbol: string) => entry(symbol).shapes,
  canUndo: (symbol: string) => entry(symbol).past.length > 0,

  /** 그린 것을 바꾼다. 바꾸기 전의 모습은 되돌리기에 남는다. */
  set(symbol: string, shapes: readonly Shape[]) {
    const e = entry(symbol);
    e.past = [...e.past, e.shapes].slice(-HISTORY);
    put(symbol, e, shapes);
  },

  undo(symbol: string) {
    const e = entry(symbol);
    const before = e.past.at(-1);
    if (!before) return;
    e.past = e.past.slice(0, -1);
    put(symbol, e, before);
  },

  subscribe(symbol: string, f: () => void): () => void {
    const { listeners } = entry(symbol);
    listeners.add(f);
    return () => void listeners.delete(f);
  },
};
