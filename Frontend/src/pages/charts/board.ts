import { createSavedStore } from "@/lib/store";
import type { ChartInterval } from "@/lib/types";

// 칸의 구성(FE-MULTI-01). 1칸부터 9칸까지 나누고, 이름을 붙여 저장한다. 브라우저에 둔다(명세 9장).

export const CELL_LIMIT = 9;
export const NAME_LIMIT = 20;
export const SAVED_LIMIT = 30;

export interface Cell { id: number; code: string | null; interval: ChartInterval }
export interface Board {
  split: string;
  /** 보이는 칸이 앞에 온다. 칸을 줄였다가 다시 늘리면 뒤에 남은 것이 돌아온다. */
  cells: Cell[];
  /** 봉 길이가 같은 칸끼리 보는 구간과 십자선을 맞출지(FE-MULTI-02). */
  sync: boolean;
}
export interface SavedBoard { name: string; split: string; cells: Omit<Cell, "id">[] }

export interface Split { id: string; label: string; count: number; rows: number[] }
const split = (id: string, label: string, ...rows: number[]): Split => ({ id, label, rows, count: rows.reduce((sum, count) => sum + count, 0) });
/** 단추로 고르는 나누기. 줄마다 칸이 몇 개인지 적는다. "3"만 왼쪽에 큰 칸이 있다. */
export const SPLITS: Split[] = [
  split("1", "한 칸", 1), split("2-columns", "좌우 두 칸", 2), split("2-rows", "위아래 두 칸", 1, 1), split("3", "큰 칸 하나와 두 칸", 1, 2),
  split("4", "네 칸", 2, 2), split("6", "여섯 칸", 3, 3), split("9", "아홉 칸", 3, 3, 3),
];
/** 단추는 없고 칸을 빼거나 채울 때 쓰는 나누기. */
const OTHERS: Split[] = [split("5", "다섯 칸", 2, 3), split("7", "일곱 칸", 2, 2, 3), split("8", "여덟 칸", 2, 3, 3)];

export const splitOf = (id: string): Split => [...SPLITS, ...OTHERS].find((item) => item.id === id) ?? SPLITS[1];
export const splitFor = (count: number): string => (count === 2 ? "2-columns" : String(Math.min(CELL_LIMIT, Math.max(1, count))));

export interface Area { column: string; row: string }
/** 칸이 놓일 자리. 가로를 여섯으로 나눈 틀에 놓는다. */
export function areasOf(id: string): { areas: Area[]; rows: number } {
  if (id === "3") return { rows: 2, areas: [{ column: "1 / span 3", row: "1 / span 2" }, { column: "4 / span 3", row: "1" }, { column: "4 / span 3", row: "2" }] };
  const { rows } = splitOf(id);
  return { rows: rows.length, areas: rows.flatMap((count, row) => Array.from({ length: count }, (_, index) => ({ column: `${index * (6 / count) + 1} / span ${6 / count}`, row: String(row + 1) }))) };
}

const DEFAULT_INTERVAL: ChartInterval = "5m";
let lastId = 0;
const newId = (cells: Cell[]) => (lastId = Math.max(lastId, ...cells.map((cell) => cell.id), 0) + 1);

/** 칸이 모자라면 빈 칸을 더한다. 넘치면 뒤에 감춰 둔다. */
function padded(cells: Cell[], count: number): Cell[] {
  const next = [...cells];
  while (next.length < count) next.push({ id: newId(next), code: null, interval: next.at(-1)?.interval ?? DEFAULT_INTERVAL });
  return next;
}

export const cellsOf = (board: Board): Cell[] => board.cells.slice(0, splitOf(board.split).count);
export const divide = (board: Board, id: string): Board => ({ ...board, split: id, cells: padded(board.cells, splitOf(id).count) });
export const patchCell = (board: Board, id: number, patch: Partial<Omit<Cell, "id">>): Board => ({ ...board, cells: board.cells.map((cell) => (cell.id === id ? { ...cell, ...patch } : cell)) });
export const removeCell = (board: Board, id: number): Board => {
  const cells = board.cells.filter((cell) => cell.id !== id);
  const count = splitOf(board.split).count - 1;
  return count < 1 ? board : { ...board, split: splitFor(count), cells: padded(cells, count) };
};
/** 보이는 칸을 이 종목들로 채운다. 종목의 수에 맞게 칸을 나누고, 봉 길이는 있던 칸의 것을 쓴다(FE-MULTI-04). */
export function fillCells(board: Board, codes: string[]): Board {
  const wanted = [...new Set(codes)].slice(0, CELL_LIMIT);
  if (wanted.length === 0) return board;
  const common = commonInterval(cellsOf(board));
  const cells = padded(board.cells, wanted.length).map((cell, index) => (index < wanted.length ? { ...cell, code: wanted[index], interval: common ?? cell.interval } : cell));
  return { ...board, split: splitFor(wanted.length), cells };
}
export const setIntervals = (board: Board, interval: ChartInterval): Board => ({ ...board, cells: board.cells.map((cell) => ({ ...cell, interval })) });

/** 보이는 칸의 봉 길이가 모두 같으면 그 길이. */
export function commonInterval(cells: Cell[]): ChartInterval | null {
  const interval = cells[0]?.interval ?? null;
  return cells.every((cell) => cell.interval === interval) ? interval : null;
}

export function saveBoard(saved: SavedBoard[], name: string, board: Board): SavedBoard[] {
  const title = name.trim().slice(0, NAME_LIMIT);
  if (!title) return saved;
  const item: SavedBoard = { name: title, split: board.split, cells: cellsOf(board).map(({ code, interval }) => ({ code, interval })) };
  const at = saved.findIndex((other) => other.name === title);
  return at < 0 ? [item, ...saved].slice(0, SAVED_LIMIT) : saved.map((other, index) => (index === at ? item : other));
}
export const loadBoard = (board: Board, saved: SavedBoard): Board => ({ ...board, split: saved.split, cells: saved.cells.map((cell, index) => ({ ...cell, id: board.cells[index]?.id ?? newId(board.cells) })) });

const FIRST: Board = { split: "2-columns", sync: true, cells: [{ id: 1, code: null, interval: DEFAULT_INTERVAL }, { id: 2, code: null, interval: DEFAULT_INTERVAL }] };
export const boardStore = createSavedStore<Board>("charts:board", FIRST);
export const savedBoards = createSavedStore<SavedBoard[]>("charts:saved", []);
