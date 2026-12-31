import { alchemyExamples } from './alchemyExamples';
import { trades } from './compile';
import type { Strategy } from './types';

/**
 * 전략을 이 브라우저에 저장한다. 로그인이 생겨 서버에 저장할 곳이 정해질 때까지 쓴다(#98).
 * 다른 기기나 다른 브라우저에서는 보이지 않고, 브라우저의 저장 공간을 지우면 사라진다.
 * 새 전략을 시작할 때 고르는 예제는 언어 팀이 저장소에 써 둔 전략이다(alchemyExamples.ts).
 * 코드가 맞는지, 매매 규칙이 있는지는 여기서 알 수 없어서 맞는 코드로 적어 둔다. 종목은 코드에 없으므로 돌릴 때 고른다.
 */

const KEY = 'stock-studio.strategies.saved';
const NAME_MAX = 60;
const ONE = /^\/strategies\/(\d+)$/;

/** 답과 함께 알리는 실패. status 는 HTTP 와 같은 뜻이다 */
export class LocalRefusal extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

type Saved = Pick<Strategy, 'id' | 'name' | 'source' | 'created' | 'updated'>;

function read(): Saved[] {
  try {
    const rows: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(rows) ? (rows as Saved[]) : [];
  } catch {
    return [];
  }
}

function write(rows: Saved[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(rows));
  } catch {
    throw new LocalRefusal('브라우저의 저장 공간에 쓰지 못했어요. 저장 공간이 가득 찼거나 막혀 있어요.', 507);
  }
}

const rowOf = (s: Saved): Strategy => ({
  ...s, chart_only: !trades(s.source), ok: true, errors: 0, needs_stock: true, run: null, run_outdated: false, last_backtest: null,
});

const now = () => Math.floor(Date.now() / 1_000);

/** 이미 있는 이름이면 뒤에 번호를 붙인다. "새 전략", "새 전략 2", "새 전략 3" */
function freeName(wanted: string, rows: readonly Saved[]): string {
  const base = wanted.trim().slice(0, NAME_MAX) || '새 전략';
  const taken = new Set(rows.map((r) => r.name));
  if (!taken.has(base)) return base;
  for (let n = 2; ; n += 1) {
    const name = `${base.slice(0, NAME_MAX - 1 - String(n).length)} ${n}`;
    if (!taken.has(name)) return name;
  }
}

function found(rows: Saved[], id: number): Saved {
  const row = rows.find((r) => r.id === id);
  if (!row) throw new LocalRefusal('지워진 전략이에요.', 404);
  return row;
}

/** 전략을 읽고 쓰는 요청이면 답을 돌려준다. 다른 요청이면 undefined 다 */
export function localStrategies(method: string, path: string, body?: unknown): unknown {
  if (path === '/strategies/examples') return method === 'GET' ? alchemyExamples : undefined;
  if (path === '/strategies') {
    const rows = read();
    if (method === 'GET') return rows.toSorted((a, b) => b.updated - a.updated).map(rowOf);
    if (method !== 'POST') return undefined;
    const { name, source } = (body ?? {}) as { name?: string; source?: string };
    const made: Saved = {
      id: Math.max(0, ...rows.map((r) => r.id)) + 1, name: freeName(name ?? '', rows), source: source ?? '', created: now(), updated: now(),
    };
    write([...rows, made]);
    return rowOf(made);
  }
  const id = Number(ONE.exec(path)?.[1]);
  if (!id) return undefined;
  const rows = read();
  const row = found(rows, id);
  if (method === 'GET') return rowOf(row);
  if (method === 'DELETE') {
    write(rows.filter((r) => r.id !== id));
    return null;
  }
  if (method !== 'PUT') return undefined;
  const { name, source, base } = (body ?? {}) as { name?: string; source?: string; base?: string };
  // 다른 탭에서 먼저 고쳤으면 덮어쓰지 않는다. 화면이 두 코드를 보여 주고 고르게 한다
  if (source !== undefined && base !== undefined && row.source !== base && row.source !== source) {
    throw new LocalRefusal('다른 곳에서 이 전략을 고쳤어요.', 409);
  }
  const next: Saved = {
    ...row,
    name: name === undefined ? row.name : freeName(name, rows.filter((r) => r.id !== id)),
    source: source ?? row.source,
    updated: now(),
  };
  write(rows.map((r) => (r.id === id ? next : r)));
  return rowOf(next);
}
