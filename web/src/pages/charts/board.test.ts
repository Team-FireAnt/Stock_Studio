import { expect, it } from 'vitest';
import {
  filled, FIRST, isBoard, isSavedList, keep, put, sharedTf, SHAPES, shownIn, swap, withTf, type Board,
} from './board';

const names = (b: Board) => shownIn(b).map((c) => c?.stock.name ?? '빈칸');
const stock = (name: string) => ({ symbol: name, name, market: 'KOSPI' as const });
const FOUR = filled({ ...FIRST, shape: 'four' }, ['SK하이닉스', '한미반도체', '삼성전자', '주성엔지니어링'].map(stock));

it('처음에는 두 칸이 차 있고, 늘린 칸은 비어 있다', () => {
  expect(names(FIRST)).toEqual(['SK하이닉스', '한미반도체']);
  expect(names({ ...FIRST, shape: 'four' })).toEqual(['SK하이닉스', '한미반도체', '빈칸', '빈칸']);
});

it('칸을 줄였다가 늘리면 안 보이던 칸이 그대로 나온다', () => {
  const one: Board = { ...FOUR, shape: 'one' };
  expect(names(one)).toEqual(['SK하이닉스']);
  expect(names({ ...one, shape: 'four' })).toEqual(names(FOUR));
  expect(names({ ...one, shape: 'six' }).slice(4)).toEqual(['빈칸', '빈칸']);
});

it('두 칸의 자리를 바꾸고, 빈칸과도 바꿀 수 있다', () => {
  expect(names(swap(FOUR, 0, 3))).toEqual(['주성엔지니어링', '한미반도체', '삼성전자', 'SK하이닉스']);
  expect(names(swap(put(FOUR, 1, null), 1, 0))).toEqual(['빈칸', 'SK하이닉스', '삼성전자', '주성엔지니어링']);
});

it('봉의 길이가 하나라도 다르면 모두 같은 길이는 없다. 안 보이는 칸은 세지 않는다', () => {
  expect(sharedTf(FIRST)).toBe('5m');
  const mixed = put(FOUR, 3, { ...FOUR.cells[3]!, tf: '1m' });
  expect(sharedTf(mixed)).toBeNull();
  expect(sharedTf({ ...mixed, shape: 'three' })).toBe('5m');
  expect(sharedTf(withTf(mixed, '60m'))).toBe('60m');
});

it('종목을 한꺼번에 채우면 보이는 칸만 바뀌고 모자란 칸은 비운다', () => {
  const board = filled({ ...withTf(FOUR, '1w'), shape: 'three' }, [stock('가'), stock('나')]);
  expect(names(board)).toEqual(['가', '나', '빈칸']);
  expect(board.cells[0]!.tf).toBe('1w');
  expect(board.cells[3]!.stock.name).toBe('주성엔지니어링');
});

it('빈칸을 채우면 다른 칸과 같은 봉으로 시작한다', () => {
  const board = filled(put(withTf(FIRST, '10m'), 1, null), ['가', '나', '다', '라'].map(stock));
  expect(board.cells[1]!.tf).toBe('10m');
});

it('저장한 것이 지금 모양과 다르면 쓰지 않는다', () => {
  const read = (v: unknown) => isBoard(JSON.parse(JSON.stringify(v)));
  expect(read(FIRST)).toBe(true);
  for (const tf of ['1m', '60m', '1d', '1y', 'tick'] as const) expect(read(withTf(FIRST, tf))).toBe(true);
  expect(read({ ...FIRST, shape: '5' })).toBe(false);
  expect(read({ ...FIRST, cells: FIRST.cells.slice(1) })).toBe(false);
  expect(read(put(FIRST, 0, { ...FIRST.cells[0]!, tf: '2m' as never }))).toBe(false);
  expect(isBoard(null)).toBe(false);
  expect(isSavedList([{ name: '반도체', board: FIRST }])).toBe(true);
  expect(isSavedList([{ name: '반도체' }])).toBe(false);
});

it('같은 이름으로 저장하면 그 자리의 배치를 바꾼다', () => {
  const list = keep(keep([], { name: '가', board: FIRST }), { name: '나', board: FIRST });
  const next = keep(list, { name: '가', board: { ...FIRST, shape: 'nine' } });
  expect(next.map((s) => [s.name, s.board.shape])).toEqual([['가', 'nine'], ['나', 'columns']]);
});

it('모양마다 칸의 수가 칸을 나눈 것과 맞는다', () => {
  for (const { count, cols, rows, ...more } of Object.values(SHAPES))
    expect(cols * rows - ('tall' in more ? rows - 1 : 0)).toBe(count);
});
