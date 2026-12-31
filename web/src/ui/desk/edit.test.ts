import { describe, expect, it } from 'vitest';
import { add, fits, has, join, move, remove, show, step, type Side, type Target } from './edit';
import { place, type Board } from './layout';
import { MID, mid, small, SMALL, wide, WIDE } from './sample';
import { arrange, column, row, shapeOf, tabbed, type Arrangement, type Split } from './tree';

const shape = (arrangement: Arrangement) => shapeOf(arrangement.root).slice('column('.length, -1);
const boxOf = (arrangement: Arrangement, board: Board, name: string) => {
  const { x, y, w, h } = place(arrangement, board).seats.find((s) => s.group.tabs.includes(name))!.body;
  return [x, y, w, h];
};
const heightOf = (arrangement: Arrangement, board: Board) => place(arrangement, board).height;

describe('빼기', () => {
  it('같은 줄의 이웃이 자리를 메운다', () => {
    const next = remove(wide, WIDE, 'trades');
    expect(shape(next)).toBe('row(chart column(book talk) column(order news))');
    expect(boxOf(next, WIDE, 'chart')).toEqual([0, 0, 592, 868]);
    expect(boxOf(next, WIDE, 'book')).toEqual([600, 0, 248, 560]);
  });
  it('채우던 차트를 빼면 그 칸은 남은 패널만큼 줄고, 나머지가 함께 늘어난다', () => {
    const next = remove(wide, WIDE, 'chart');
    expect(shape(next)).toBe('row(trades column(book talk) column(order news))');
    // 280 : 248 : 296 으로 1136 을 나눈다
    expect(['trades', 'book', 'order'].map((name) => boxOf(next, WIDE, name)[2])).toEqual([386, 342, 408]);
  });
  it('내려 보는 판은 뺀 줄만큼 짧아지고, 창보다 짧아지면 창을 채운다', () => {
    const next = remove(small, SMALL, 'trades');
    expect(heightOf(next, SMALL)).toBe(1_680 - 308);
    expect(boxOf(next, SMALL, 'news')).toEqual(boxOf(small, SMALL, 'news'));
    const few = ['book', 'order', 'talk', 'news'].reduce((now, name) => remove(now, SMALL, name), small);
    expect(shape(few)).toBe('chart trades');
    expect(heightOf(few, SMALL)).toBe(380 + 8 + 300);
    expect(boxOf(remove(few, SMALL, 'trades'), SMALL, 'chart')).toEqual([0, 0, 790, 680]);
  });
  it('보던 탭을 빼면 다음 탭이, 없으면 앞 탭이 보인다. 하나만 남으면 탭이 사라진다', () => {
    const shown = (arrangement: Arrangement) => place(arrangement, MID).seats.find((s) => s.path.join() === '0,1,0')!.group;
    const once = remove(mid, MID, 'order');
    expect(shown(once)).toEqual({ tabs: ['book', 'trades'], shown: 'trades' });
    const twice = remove(once, MID, 'trades');
    expect(shown(twice)).toEqual({ tabs: ['book'], shown: 'book' });
    expect(boxOf(twice, MID, 'book')[1]).toBe(0);
    expect(shown(remove(mid, MID, 'book')).shown).toBe('order');
  });
  it('모두 빼면 빈 판이고, 거기에 다시 놓을 수 있다', () => {
    const none = Object.keys(WIDE.rules).reduce((now, name) => remove(now, WIDE, name), wide);
    expect(none).toEqual({ root: { dir: 'column', parts: [] }, height: 0 });
    expect(place(none, WIDE)).toMatchObject({ height: 868, seats: [], borders: [] });
    for (const side of ['below', 'left'] as const) {
      const next = add(none, WIDE, 'news', { path: [], side });
      expect(shape(next)).toBe('news');
      expect(boxOf(next, WIDE, 'news')).toEqual([0, 0, 1_152, 868]);
    }
  });
});

describe('옮기기', () => {
  const chart = [0, 0, 0];
  const cases: [string, Target, string][] = [
    ['news', { path: chart, side: 'left' }, 'row(column(row(news chart) trades) column(book talk) order)'],
    ['news', { path: chart, side: 'right' }, 'row(column(row(chart news) trades) column(book talk) order)'],
    ['news', { path: chart, side: 'above' }, 'row(column(news chart trades) column(book talk) order)'],
    ['news', { path: chart, side: 'below' }, 'row(column(chart news trades) column(book talk) order)'],
    ['news', { path: chart, side: 'tab' }, 'row(column(chart+news trades) column(book talk) order)'],
    ['news', { path: [], side: 'above' }, 'news row(column(chart trades) column(book talk) order)'],
    ['news', { path: [], side: 'below' }, 'row(column(chart trades) column(book talk) order) news'],
    ['news', { path: [], side: 'left' }, 'row(news column(chart trades) column(book talk) order)'],
    ['news', { path: [], side: 'right' }, 'row(column(chart trades) column(book talk) order news)'],
    ['news', { path: [0, 0], side: 'right' }, 'row(column(chart trades) news column(book talk) order)'], // 칸과 칸 사이
    ['news', { path: [0, 1], side: 'below' }, 'row(column(chart trades) column(book talk news) order)'],
    ['trades', { path: [0, 0, 0], side: 'above' }, 'row(column(trades chart) column(book talk) column(order news))'],
    ['trades', { path: [0, 0, 0], side: 'right' }, 'row(chart trades column(book talk) column(order news))'], // 겹친 가로줄은 펴진다
  ];
  it.each(cases)('%s → %o', (name, target, expected) => {
    expect(shape(move(wide, WIDE, name, target))).toBe(expected);
  });

  it('같은 방향의 줄로 옮기면 쓰던 길이를 가져간다', () => {
    const next = move(small, SMALL, 'talk', { path: [1, 0], side: 'left' });
    expect(shape(next)).toBe('chart row(talk book order) news trades');
    expect(heightOf(next, SMALL)).toBe(1_680);
    const taller = { ...small, root: { ...small.root, parts: small.root.parts.with(3, { ...small.root.parts[3]!, size: 420 }) }, height: 1_800 };
    const up = move(taller, SMALL, 'trades', { path: [0], side: 'above' });
    expect(shape(up)).toBe('trades chart row(book order) row(talk news)');
    expect([boxOf(up, SMALL, 'trades'), heightOf(up, SMALL)]).toEqual([[0, 0, 790, 420], 1_800]);
  });
  it('내려 보는 판에 새 줄을 놓으면 다른 줄은 그대로고 판이 길어진다', () => {
    const next = add(small, SMALL, 'flow', { path: [1], side: 'above' });
    expect(shape(next)).toBe('chart flow row(book order) row(talk news) trades');
    expect(heightOf(next, SMALL)).toBe(1_680 + 308);
    expect([boxOf(next, SMALL, 'flow'), boxOf(next, SMALL, 'order')]).toEqual([[0, 388, 790, 300], [399, 696, 391, 636]]);
  });
  it('창에 맞던 판에서는 그 안에서 다시 나눈다', () => {
    const next = add(wide, WIDE, 'flow', { path: [0, 2, 1], side: 'below' });
    expect(heightOf(next, WIDE)).toBe(868);
    // 500 + 300 + 300 을 852 에 넣는다
    expect(['order', 'news', 'flow'].map((name) => boxOf(next, WIDE, name)[3])).toEqual([387, 233, 232]);
    expect(boxOf(next, WIDE, 'chart')).toEqual([0, 0, 592, 560]);
  });
  it('탭으로 들어가면 바로 보이고, 나오면 남은 것이 보인다', () => {
    const into = move(mid, MID, 'news', { path: [0, 1, 0], side: 'tab' });
    expect(shape(into)).toBe('row(column(chart talk) book+order+trades+news)');
    expect(place(into, MID).seats.at(-1)!.group.shown).toBe('news');
    const out = move(mid, MID, 'order', { path: [0, 1, 0], side: 'below' });
    expect(shape(out)).toBe('row(column(chart talk) column(book+trades order news))');
    expect(place(out, MID).seats[2]!.group.shown).toBe('trades');
  });
});

describe('좁은 곳', () => {
  it('최소 너비가 다 들어가야 놓을 수 있다', () => {
    const beside = (board: Board, name: string, path: number[]) => fits(move(wide, board, name, { path, side: 'right' }), wide, board);
    // 차트 360, 호가 210, 주문 264 에 뉴스 240 과 틈 셋을 더하면 1098
    expect(beside(WIDE, 'news', [])).toBe(true);
    expect(beside({ ...WIDE, width: 1_098 }, 'news', [])).toBe(true);
    expect(beside({ ...WIDE, width: 1_097 }, 'news', [])).toBe(false);
  });
  it('이미 넘치는 판에서는 더 나빠지지만 않으면 된다', () => {
    const tight = { ...WIDE, width: 700 };
    expect(fits(move(wide, tight, 'news', { path: [], side: 'below' }), wide, tight)).toBe(true);
    expect(fits(move(wide, tight, 'news', { path: [], side: 'right' }), wide, tight)).toBe(false);
  });
});

describe('화살표 키', () => {
  const go = (from: Arrangement, board: Board, name: string, ...sides: Side[]) =>
    sides.reduce<Arrangement | null>((now, side) => now && (step(now, board, name, side)?.next ?? null), from);
  const after = (...args: Parameters<typeof go>) => {
    const next = go(...args);
    return next && shape(next);
  };
  it('같은 줄에서는 이웃 칸과 순서를 바꾼다', () => {
    expect(step(wide, WIDE, 'trades', 'above')).toMatchObject({ how: 'past', past: ['chart'] });
    expect(after(wide, WIDE, 'trades', 'above')).toBe('row(column(trades chart) column(book talk) column(order news))');
    expect(boxOf(go(wide, WIDE, 'trades', 'above')!, WIDE, 'trades')).toEqual([0, 0, 592, 300]);
    expect(step(small, SMALL, 'trades', 'above')).toMatchObject({ how: 'past', past: ['talk', 'news'] });
    expect(after(small, SMALL, 'trades', 'above', 'above')).toBe('chart trades row(book order) row(talk news)');
    expect(after(wide, WIDE, 'trades', 'above', 'below')).toBe(shape(wide));
  });
  it('다른 줄의 이웃과는 자리를 맞바꾼다', () => {
    expect(step(wide, WIDE, 'talk', 'left')).toMatchObject({ how: 'past', past: ['trades'] });
    expect(after(wide, WIDE, 'talk', 'left')).toBe('row(column(chart talk) column(book trades) column(order news))');
    const next = go(wide, WIDE, 'chart', 'right')!;
    expect(shape(next)).toBe('row(column(book trades) column(chart talk) column(order news))');
    // 차트가 나간 칸은 체결의 280 이 되고, 차트가 든 칸이 남는 자리를 채운다
    expect([boxOf(next, WIDE, 'book')[2], boxOf(next, WIDE, 'chart')[2]]).toEqual([280, 1_152 - 16 - 280 - 296]);
  });
  it('이웃이 없으면 판의 끝에서 줄을 통째로 차지하고, 거기서는 더 가지 않는다', () => {
    expect(step(wide, WIDE, 'trades', 'below')).toMatchObject({ how: 'edge', past: [] });
    expect(after(wide, WIDE, 'trades', 'below')).toBe('row(chart column(book talk) column(order news)) trades');
    expect(after(wide, WIDE, 'trades', 'below', 'below')).toBeNull();
    expect(after(wide, WIDE, 'news', 'right', 'right')).toBeNull();
  });
  it('탭으로 함께 있으면 그 자리의 옆으로 나온다', () => {
    expect(step(mid, MID, 'order', 'below')).toMatchObject({ how: 'out', past: [] });
    expect(after(mid, MID, 'order', 'below')).toBe('row(column(chart talk) column(book+trades order news))');
  });
  it('좁아서 놓을 수 없으면 움직이지 않는다', () => {
    expect(after(mid, { ...MID, width: 700 }, 'order', 'left')).toBeNull();
  });
});

describe('이웃의 탭이 되기', () => {
  it('그쪽 이웃과 한자리를 쓰고 바로 앞에 보인다', () => {
    const done = join(wide, WIDE, 'order', 'left')!;
    expect(shape(done.next)).toBe('row(column(chart trades) column(book+order talk) news)');
    expect(done).toMatchObject({ how: 'tab', past: ['book'] });
    expect(place(done.next, WIDE).seats.find((s) => s.group.tabs.length > 1)!.group.shown).toBe('order');
    expect(shape(join(done.next, WIDE, 'talk', 'above')!.next)).toBe('row(column(chart trades) book+order+talk news)');
  });
  it('그쪽에 이웃이 없으면 하지 않는다', () => {
    expect(join(wide, WIDE, 'chart', 'left')).toBeNull();
    expect(join(wide, WIDE, 'chart', 'above')).toBeNull();
  });
});

describe('숨은 탭 꺼내기', () => {
  it('앞으로 나오고 나머지는 그대로다', () => {
    const next = show(mid, MID.rules, 'book');
    expect(place(next, MID).seats[2]!.group).toEqual({ tabs: ['book', 'order', 'trades'], shown: 'book' });
    expect(boxOf(next, MID, 'book')).toEqual(boxOf(mid, MID, 'order'));
  });
  it('이미 보이거나 판에 없으면 바뀌는 것이 없다', () => {
    expect(show(mid, MID.rules, 'order')).toBe(mid);
    expect(show(mid, MID.rules, 'flow')).toBe(mid);
    expect([has(mid, 'book'), has(mid, 'flow')]).toEqual([true, false]);
  });
});

it('어떻게 겹쳐 있든 같은 방향의 줄은 하나로 펴고, 칸의 비율은 지킨다', () => {
  const nested = arrange(column(row(column('chart', 'trades'), 'talk')), WIDE.rules);
  const next = remove(nested, WIDE, 'talk'); // 가로줄이 사라지면서 안의 세로줄이 바깥 세로줄에 들어간다
  expect(shape(next)).toBe('chart trades');
  const sizes = (next.root as Split).parts.map((p) => p.size);
  expect(sizes[0]! / sizes[1]!).toBeCloseTo(500 / 300, 9);
  expect(shapeOf(arrange(column(tabbed(['a', 'b'], 'a')), { a: WIDE.rules.chart!, b: WIDE.rules.book! }).root)).toBe('column(a+b)');
});
