import type { StockRef, Timeframe } from '../../api/types';
import type { ChartKind } from '../../chart';
import { TF_LABEL } from '../../chart/time';
import { FIRST_FRAME } from '../../parts/timeframe';

/** 칸 하나에 띄운 차트 */
export interface Cell {
  stock: StockRef;
  tf: Timeframe;
  kind: ChartKind;
}

/** 칸을 나누는 모양. tall 이면 첫 칸이 왼쪽 줄을 다 쓴다 */
interface Grid {
  count: number;
  cols: number;
  rows: number;
  tall?: boolean;
  label: string;
}
export const SHAPES = {
  one: { count: 1, cols: 1, rows: 1, label: '한 칸' },
  columns: { count: 2, cols: 2, rows: 1, label: '좌우 두 칸' },
  rows: { count: 2, cols: 1, rows: 2, label: '위아래 두 칸' },
  three: { count: 3, cols: 2, rows: 2, tall: true, label: '세 칸' },
  four: { count: 4, cols: 2, rows: 2, label: '네 칸' },
  six: { count: 6, cols: 3, rows: 2, label: '여섯 칸' },
  nine: { count: 9, cols: 3, rows: 3, label: '아홉 칸' },
} as const satisfies Record<string, Grid>;
export type Shape = keyof typeof SHAPES;
export const gridOf = (shape: Shape): Grid => SHAPES[shape];

/** 화면 하나의 배치 */
export interface Board {
  shape: Shape;
  /** 언제나 아홉 칸. 모양이 작아서 안 보이는 칸도 기억해 두고, 다시 늘리면 그대로 나온다 */
  cells: readonly (Cell | null)[];
  /** 십자선의 시각과 보는 구간을 함께 움직일지 */
  sync: boolean;
  /** 차트에 겹쳐 그릴 전략의 번호 */
  overlay: number | null;
}

const MOST = 9;
const cell = (symbol: string, name: string, market: StockRef['market']): Cell =>
  ({ stock: { symbol, name, market }, tf: FIRST_FRAME, kind: 'candle' });

/** 처음 여는 화면: SK하이닉스와 납품하는 한미반도체. 칸을 늘리면 빈칸이 나오고, 거기에 띄울 종목은 보는 사람이 고른다 */
export const FIRST: Board = {
  shape: 'columns', sync: true, overlay: null,
  cells: fit([cell('000660', 'SK하이닉스', 'KOSPI'), cell('042700', '한미반도체', 'KOSPI')]),
};

function fit(cells: readonly (Cell | null)[]): (Cell | null)[] {
  return Array.from({ length: MOST }, (_, i) => cells[i] ?? null);
}

export const shownIn = ({ shape, cells }: Board) => cells.slice(0, SHAPES[shape].count);

export const put = (board: Board, at: number, next: Cell | null): Board =>
  ({ ...board, cells: board.cells.map((c, i) => (i === at ? next : c)) });

export const swap = (board: Board, a: number, b: number): Board =>
  ({ ...board, cells: board.cells.map((_, i) => board.cells[i === a ? b : i === b ? a : i] ?? null) });

/** 보이는 칸의 봉 길이가 모두 같으면 그 길이 */
export function sharedTf(board: Board): Timeframe | null {
  const [first, ...rest] = new Set(shownIn(board).flatMap((c) => c?.tf ?? []));
  return first && rest.length === 0 ? first : null;
}
/** 안 보이는 칸까지 바꾼다. 칸을 늘렸을 때 혼자 다른 봉이 나오지 않게 한다 */
export const withTf = (board: Board, tf: Timeframe): Board =>
  ({ ...board, cells: board.cells.map((c) => c && { ...c, tf }) });

/** 보이는 칸을 이 종목들로 채운다. 봉의 길이와 모양은 칸마다 그대로 두고, 종목이 모자라면 남는 칸을 비운다 */
export function filled(board: Board, stocks: readonly StockRef[]): Board {
  const { count } = SHAPES[board.shape];
  return {
    ...board,
    cells: board.cells.map((c, i) => {
      if (i >= count) return c;
      const next = stocks[i];
      if (!next) return null;
      const { symbol, name, market } = next;
      return { stock: { symbol, name, market }, ...lookOf(board, c) };
    }),
  };
}

/** 새로 채우는 칸은 다른 칸과 같은 봉으로 시작한다 */
export const lookOf = (board: Board, c: Cell | null): Pick<Cell, 'tf' | 'kind'> =>
  c ? { tf: c.tf, kind: c.kind } : { tf: sharedTf(board) ?? FIRST_FRAME, kind: 'candle' };

// ---- 저장한 것 읽기 ----------------------------------------------------------------

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null;

function isCell(v: unknown): v is Cell {
  if (!isObject(v) || !isObject(v.stock)) return false;
  const { symbol, name, market } = v.stock;
  return typeof symbol === 'string' && typeof name === 'string' && (market === 'KOSPI' || market === 'KOSDAQ')
    && typeof v.tf === 'string' && v.tf in TF_LABEL && (v.kind === 'candle' || v.kind === 'line' || v.kind === 'area');
}

export const isBoard = (v: unknown): v is Board =>
  isObject(v) && typeof v.shape === 'string' && v.shape in SHAPES && typeof v.sync === 'boolean'
  && (v.overlay === null || Number.isInteger(v.overlay))
  && Array.isArray(v.cells) && v.cells.length === MOST && v.cells.every((c) => c === null || isCell(c));

/** 이름을 붙여 저장한 배치 */
export interface Saved {
  name: string;
  board: Board;
}
export const isSavedList = (v: unknown): v is readonly Saved[] =>
  Array.isArray(v) && v.every((s) => isObject(s) && typeof s.name === 'string' && isBoard(s.board));

export const sameBoard = (a: Board, b: Board) => JSON.stringify(a) === JSON.stringify(b);

/** 같은 이름이 있으면 그 자리의 것을 바꾼다 */
export function keep(list: readonly Saved[], next: Saved): Saved[] {
  return list.some((s) => s.name === next.name) ? list.map((s) => (s.name === next.name ? next : s)) : [...list, next];
}
