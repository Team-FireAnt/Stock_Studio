import { describe, expect, it } from 'vitest';
import { place, resize, restore, type Board, type Border } from './layout';
import { MID, mid, RULES, small, SMALL, wide, WIDE } from './sample';
import { arrange, column, isArrangement, row, tabbed, type Arrangement } from './tree';

/** 패널마다 [x, y, 너비, 높이]. 숨은 탭도 앞의 것과 같은 자리다 */
function boxes(arrangement: Arrangement, board: Board) {
  const all = place(arrangement, board).seats.flatMap(({ group, body: b }) => group.tabs.map((name) => [name, [b.x, b.y, b.w, b.h]]));
  return Object.fromEntries(all) as Record<string, number[]>;
}
const borderAt = (arrangement: Arrangement, board: Board, path: number[], line: number): Border =>
  place(arrangement, board).borders.find((b) => b.line === line && b.path.join() === path.join())!;

describe('배치를 판에 펴기', () => {
  it('정해진 칸은 처음 크기고 차트가 남는 자리를 채운다', () => {
    expect(boxes(wide, WIDE)).toEqual({
      chart: [0, 0, 592, 560], trades: [0, 568, 592, 300],
      book: [600, 0, 248, 560], talk: [600, 568, 248, 300],
      order: [856, 0, 296, 560], news: [856, 568, 296, 300],
    });
  });
  it('창이 낮으면 줄이지 않고 내려 본다', () => {
    const low = place(wide, { ...WIDE, room: 700 });
    expect([low.height, low.long]).toEqual([808, true]);
    expect(boxes(wide, { ...WIDE, room: 700 }).chart).toEqual([0, 0, 592, 500]);
    expect(place(wide, WIDE)).toMatchObject({ height: 868, long: false });
  });
  it('탭이 있는 묶음은 탭의 높이만큼 아래에서 시작한다', () => {
    expect(boxes(mid, MID)).toEqual({
      chart: [0, 0, 565, 548], talk: [0, 556, 565, 300],
      book: [573, 48, 340, 500], order: [573, 48, 340, 500], trades: [573, 48, 340, 500], news: [573, 556, 340, 300],
    });
  });
  it('채우는 패널이 없는 줄은 칸들이 비율대로 나눠 갖는다', () => {
    expect(boxes(small, SMALL)).toEqual({
      chart: [0, 0, 790, 380],
      book: [0, 388, 391, 636], order: [399, 388, 391, 636],
      talk: [0, 1032, 391, 340], news: [399, 1032, 391, 340],
      trades: [0, 1380, 790, 300],
    });
  });
  it('모자라면 비율대로 줄고, 최소에 닿은 칸은 멈춘다', () => {
    const stack = { ...arrange(column('order', 'news', 'trades'), RULES), height: 0 };
    // 500 + 300 + 300 을 684 에 넣는다. 311 : 186.5 : 186.5
    expect(boxes(stack, { ...WIDE, room: 700 })).toEqual({ order: [0, 0, 1152, 311], news: [0, 319, 1152, 186], trades: [0, 513, 1152, 187] });
    // 644 에 넣으면 주문이 293 이 되므로 300 에서 멈추고, 남은 344 를 둘이 나눈다
    expect(boxes(stack, { ...WIDE, room: 660 })).toEqual({ order: [0, 0, 1152, 300], news: [0, 308, 1152, 172], trades: [0, 488, 1152, 172] });
    // 최소를 더한 것보다 창이 낮으면 판이 길어진다
    expect(place(stack, { ...WIDE, room: 500 })).toMatchObject({ height: 300 + 150 + 150 + 16, long: true });
  });
  it('최소도 다 들어가지 않는 너비에서는 최소에 비례해 줄어든다', () => {
    const side = arrange(column(row('book', 'trades')), RULES);
    expect(boxes(side, { ...WIDE, width: 308 })).toMatchObject({ book: [0, 0, 150, 868], trades: [158, 0, 150, 868] });
  });
});

describe('경계', () => {
  it('이웃한 칸 사이마다 있고, 양쪽 패널의 최소 크기까지 간다', () => {
    const list = place(wide, WIDE).borders.map(({ dir, at, min, max, box }) => [dir, at, min, max, box.x, box.y, box.w, box.h]);
    expect(list).toEqual([
      ['column', 560, 260, 710, 0, 560, 592, 8], // 차트 | 체결
      ['row', 592, 360, 630, 592, 0, 8, 868], // 차트와 체결 | 호가와 커뮤니티
      ['column', 560, 200, 710, 600, 560, 248, 8],
      ['row', 848, 810, 880, 848, 0, 8, 868],
      ['column', 560, 300, 710, 856, 560, 296, 8],
    ]);
  });
  it('내려 보는 판에서는 줄의 아래쪽마다 있고, 끌면 판이 길어진다', () => {
    const rows = place(small, SMALL).borders.filter((b) => b.pushes);
    expect(rows.map((b) => b.at)).toEqual([380, 1_024, 1_372, 1_680]);
    const next = resize(small, SMALL, rows[1]!, 1_124);
    expect(place(next, SMALL).height).toBe(1_780);
    expect(boxes(next, SMALL)).toMatchObject({ chart: [0, 0, 790, 380], order: [399, 388, 391, 736], talk: [0, 1132, 391, 340] });
    expect(place(resize(small, SMALL, rows[3]!, 0), SMALL).height).toBe(1_680 - 300 + 150);
  });
  it('자리를 주고받을 때는 다른 칸이 움직이지 않는다', () => {
    const next = resize(wide, WIDE, borderAt(wide, WIDE, [0], 1), 860);
    expect(boxes(next, WIDE)).toMatchObject({ chart: [0, 0, 592, 560], book: [600, 0, 260, 560], order: [868, 0, 284, 560] });
    expect(boxes(resize(wide, WIDE, borderAt(wide, WIDE, [0], 0), -50), WIDE)).toMatchObject({ chart: [0, 0, 360, 560], book: [368, 0, 480, 560] });
  });
  it('넓혀 놓은 옆 칸은 창이 좁아져도 그대로고 차트가 먼저 줄어든다', () => {
    const next = resize(wide, WIDE, borderAt(wide, WIDE, [0], 0), 572); // 호가를 20 넓혔다
    expect(boxes(next, { ...WIDE, width: 1_060 })).toMatchObject({ chart: [0, 0, 480, 560], book: [488, 0, 268, 560], order: [764, 0, 296, 560] });
  });
  it('줄여 놓은 차트는 그 높이로 남는다', () => {
    const next = resize(wide, WIDE, borderAt(wide, WIDE, [0, 0], 0), 300);
    expect(boxes(next, WIDE)).toMatchObject({ chart: [0, 0, 592, 300], trades: [0, 308, 592, 560] });
  });
  it('처음 크기로 돌리면 그 경계의 양쪽만 돌아간다', () => {
    const first = resize(wide, WIDE, borderAt(wide, WIDE, [0], 0), 560);
    const both = resize(first, WIDE, borderAt(first, WIDE, [0], 1), 830);
    expect(boxes(both, WIDE)).toMatchObject({ book: [568, 0, 262, 560], order: [838, 0, 314, 560] });
    expect(boxes(restore(both, WIDE, borderAt(both, WIDE, [0], 0)), WIDE)).toMatchObject({ chart: [0, 0, 574, 560], book: [582, 0, 248, 560], order: [838, 0, 314, 560] });
    expect(boxes(restore(both, WIDE, borderAt(both, WIDE, [0], 1)), WIDE)).toEqual(boxes(wide, WIDE));
  });
  it('내려 보는 판에서는 위쪽 줄만 처음 높이로 돌아간다', () => {
    const next = resize(small, SMALL, borderAt(small, SMALL, [], 1), 1_224);
    const back = restore(next, SMALL, borderAt(next, SMALL, [], 1));
    expect(back).toEqual(small);
  });
  it('반으로 나눈 줄은 처음 크기로 돌리면 다시 반이 된다', () => {
    const next = resize(small, SMALL, borderAt(small, SMALL, [1], 0), 450);
    expect(boxes(next, SMALL)).toMatchObject({ book: [0, 388, 450, 636], order: [458, 388, 332, 636], talk: [0, 1032, 391, 340] });
    expect(boxes(next, { ...SMALL, width: 598 })).toMatchObject({ book: [0, 388, 326, 636], order: [334, 388, 264, 636] });
    expect(boxes(restore(next, SMALL, borderAt(next, SMALL, [1], 0)), SMALL)).toEqual(boxes(small, SMALL));
  });
});

describe('저장해 둔 배치', () => {
  const again = (v: unknown) => JSON.parse(JSON.stringify(v)) as Arrangement;
  it('저장했다가 읽으면 그대로다', () => {
    for (const [arrangement, { rules }] of [[wide, WIDE], [mid, MID], [small, SMALL]] as const) {
      expect(again(arrangement)).toEqual(arrangement);
      expect(isArrangement(again(arrangement), rules)).toBe(true);
    }
    expect(isArrangement({ root: { dir: 'column', parts: [] }, height: 0 }, RULES)).toBe(true); // 모두 뺀 판
  });
  it('모르는 패널, 두 번 나온 패널, 다른 모양은 쓰지 않는다', () => {
    const of = (tree: unknown) => ({ root: { dir: 'column', parts: [{ size: 300, tree }] }, height: 300 });
    const group = (name: string) => ({ tabs: [name], shown: name });
    const parts = (...trees: unknown[]) => trees.map((tree) => ({ size: 1, tree }));
    expect(isArrangement(of(group('chart')), RULES)).toBe(true);
    const bad = [
      null, 'x', [], {}, { ...of(group('chart')), height: 'x' }, { root: group('chart'), height: 1 }, { root: { dir: 'row', parts: [] }, height: 1 },
      of(null), of({}), of(group('gone')), of(group('toString')), of({ tabs: [], shown: '' }), of(tabbed(['chart', 'chart'], 'chart')), of(tabbed(['chart'], 'book')),
      of({ dir: 'row', parts: parts(group('chart')) }), of({ dir: 'row', parts: parts(group('chart'), group('chart')) }),
      of({ dir: 'column', parts: parts(group('chart'), group('book')) }), of({ dir: 'across', parts: parts(group('chart'), group('book')) }),
      of({ dir: 'row', parts: [...parts(group('chart')), { size: -1, tree: group('book') }] }), of({ dir: 'row', parts: [...parts(group('chart')), null] }),
    ];
    for (const v of bad) expect([v, isArrangement(v, RULES)]).toEqual([v, false]);
  });
});
