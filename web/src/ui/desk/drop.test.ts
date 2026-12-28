import { describe, expect, it } from 'vitest';
import { bestPlace, landing } from './drop';
import { add, has, move, remove, show, step, type Side } from './edit';
import { place, resize, restore, type Board, type Box } from './layout';
import { MID, mid, small, SMALL, wide, WIDE } from './sample';
import { arrange, column, isArrangement, row, shapeOf, type Arrangement, type Tree } from './tree';

const shape = (arrangement: Arrangement) => shapeOf(arrangement.root).slice('column('.length, -1);

describe('끌어다 놓을 자리', () => {
  const drop = (name: string, x: number, y: number, from = wide, board = WIDE) => {
    const found = landing(from, board, name, x, y);
    return found && [shape(found.next), found.box];
  };
  it('패널의 가까운 가장자리 쪽에 놓인다', () => {
    // 차트는 0,0 에서 592×560 이다. 가장자리는 120px 까지다
    expect(drop('news', 60, 280)![0]).toBe('row(column(row(news chart) trades) column(book talk) order)');
    expect(drop('news', 530, 280)![0]).toBe('row(column(row(chart news) trades) column(book talk) order)');
    expect(drop('news', 300, 60)![0]).toBe('row(column(news chart trades) column(book talk) order)');
    expect(drop('news', 300, 500)![0]).toBe('row(column(chart news trades) column(book talk) order)');
  });
  it('가운데에서는 탭으로 함께 놓인다', () => {
    expect(drop('news', 300, 280)).toEqual(['row(column(chart+news trades) column(book talk) order)', { x: 0, y: 0, w: 592, h: 560 }]);
  });
  it('판의 끝에서는 줄 하나를 통째로 차지한다', () => {
    // 뉴스 300 과 나머지 808 이 860 을 나눈다
    expect(drop('news', 300, 5)).toEqual(['news row(column(chart trades) column(book talk) order)', { x: 0, y: 0, w: 1_152, h: 233 }]);
    expect(drop('news', 5, 300)![0]).toBe('row(news column(chart trades) column(book talk) order)');
    expect(drop('news', 1_148, 300)![0]).toBe('row(column(chart trades) column(book talk) order news)');
    expect(drop('news', 300, 866)![0]).toBe('row(column(chart trades) column(book talk) order) news');
  });
  it('경계 위에서는 양쪽 칸 사이에 통째로 들어간다', () => {
    expect(drop('news', 596, 300)![0]).toBe('row(column(chart trades) news column(book talk) order)');
    expect(drop('chart', 400, 1_028, small, SMALL)![0]).toBe('row(book order) chart row(talk news) trades');
  });
  it('제자리에 놓으면 아무것도 바뀌지 않는다', () => {
    expect(landing(wide, WIDE, 'news', 1_000, 700)).toEqual({ target: null, next: wide, box: { x: 856, y: 568, w: 296, h: 300 } });
    expect(landing(wide, WIDE, 'news', 1_000, 500)).toMatchObject({ target: null, next: wide }); // 주문의 아래쪽은 뉴스가 있던 곳이다
    expect(landing(mid, MID, 'order', 740, 300)).toMatchObject({ target: null, next: mid });
  });
  it('탭으로 있던 패널은 제자리의 가장자리로 끌어서 꺼낸다', () => {
    expect(drop('order', 740, 540, mid, MID)![0]).toBe('row(column(chart talk) column(book+trades order news))');
  });
  it('좁아서 못 놓는 쪽은 건너뛰고, 아무 데도 안 되면 놓을 곳이 없다', () => {
    // 뉴스가 새 칸을 차지하면 360 + 210 + 264 + 240 + 24 = 1098 이 필요하고, 차트 옆에 서면 그보다 넓어야 한다
    expect(drop('news', 5, 300, wide, { ...WIDE, width: 1_000 })![0]).toBe('row(column(chart+news trades) column(book talk) order)');
    // 차트가 440 까지, 호가가 448 부터다. 그 틈에 못 들어가면 가까운 쪽 패널의 탭이 된다
    expect(drop('news', 442, 300, wide, { ...WIDE, width: 1_000 })![0]).toBe('row(column(chart+news trades) column(book talk) order)');
    expect(drop('news', 446, 300, wide, { ...WIDE, width: 1_000 })![0]).toBe('row(column(chart trades) column(book+news talk) order)');
    const pair = arrange(column(row('book', 'trades')), WIDE.rules);
    const narrow = { ...WIDE, width: 430 };
    expect(drop('chart', 100, 400, pair, narrow)).toBeNull(); // 어떻게 놓아도 360 + 210 + 8 이 필요하다
    expect(drop('chart', 100, 860, pair, narrow)![0]).toBe('row(book trades) chart');
  });
});

describe('자리를 고르지 않고 더하기', () => {
  const added = (from: Arrangement, board: Board, name: string) => shape(add(from, board, name, bestPlace(from, board, name)));
  it('비어 있던 곳처럼 눌리는 패널이 없는 자리에 놓는다', () => {
    expect(added(wide, WIDE, 'flow')).toBe('row(column(chart row(trades flow)) column(book talk) column(order news))');
    expect(added(small, SMALL, 'flow')).toBe('chart row(book order) row(talk news) row(trades flow)');
  });
  it('뺐다가 다시 더하면 있던 곳으로 간다', () => {
    for (const name of ['chart', 'trades', 'book', 'order', 'talk', 'news']) expect(added(remove(wide, WIDE, name), WIDE, name)).toBe(shape(wide));
    for (const name of ['chart', 'trades']) expect(added(remove(small, SMALL, name), SMALL, name)).toBe(shape(small));
    expect(added(remove(mid, MID, 'order'), MID, 'order')).toBe('row(column(chart talk) column(book+trades+order news))');
  });
  it('빈 판에도 놓는다', () => {
    const none = { root: { dir: 'column' as const, parts: [] }, height: 0 };
    expect(added(none, WIDE, 'news')).toBe('news');
  });
});

describe('아무렇게나 고쳐도 지키는 것', () => {
  let seed = 11;
  const random = () => (seed = (seed * 16_807) % 2_147_483_647) / 2_147_483_647;
  const pick = <T,>(list: readonly T[]): T => list[Math.floor(random() * list.length)]!;
  const apart = (a: Box, b: Box) => a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;

  /** 배치에서 잘못된 곳. 이름과 최소 너비는 여기서 따로 셈한다 */
  function problems(arrangement: Arrangement, board: Board, expected: ReadonlySet<string>): string[] {
    const found: string[] = [];
    const must = (fine: boolean, what: string) => fine || found.push(what);
    const min = (name: string) => board.rules[name]!.min;
    /** 든 이름과 최소 너비 */
    const read = (tree: Tree, around: string): [string[], number] => {
      if ('tabs' in tree) {
        must(tree.tabs.includes(tree.shown), '보이는 탭이 없다');
        return [tree.tabs, Math.max(...tree.tabs.map((name) => min(name)[0]))];
      }
      must(tree.dir !== around, '같은 방향의 줄이 겹쳤다');
      must(around === '' || tree.parts.length > 1, '칸이 하나뿐인 줄이 있다');
      const each = tree.parts.map((p) => read(p.tree, tree.dir));
      const widths = each.map(([, w]) => w);
      return [each.flatMap(([names]) => names), tree.dir === 'row' ? widths.reduce((a, b) => a + b + 8) : Math.max(0, ...widths)];
    };
    const [names, least] = read(arrangement.root, '');
    must([...names].sort().join() === [...expected].sort().join(), '패널이 사라지거나 두 번 나왔다');
    must(isArrangement(JSON.parse(JSON.stringify(arrangement)), board.rules), '저장했다가 읽을 수 없다');

    const { height, seats, borders } = place(arrangement, board);
    must(Number.isInteger(height) && height >= board.room, '창을 다 채우지 못했다');
    const boxes = [...seats.map((s) => s.box), ...borders.filter((b) => b.box.y < height).map((b) => b.box)];
    boxes.forEach((box, i) => {
      must(Object.values(box).every(Number.isInteger), '정수가 아닌 자리가 있다');
      must(box.x >= 0 && box.y >= 0 && box.x + box.w <= board.width && box.y + box.h <= height, '판 밖으로 나갔다');
      must(boxes.slice(i + 1).every((other) => apart(box, other)), '겹쳤다');
    });
    must(seats.length === 0 || boxes.reduce((n, b) => n + b.w * b.h, 0) === board.width * height, '빈 곳이 있다');
    for (const { group, body } of seats) {
      for (const name of group.tabs) {
        must(body.w >= min(name)[0] || least > board.width, `${name} 이 최소보다 좁다`);
        must(body.h >= min(name)[1], `${name} 이 최소보다 낮다`);
      }
    }
    return found;
  }

  it.each([['넓은 배치', wide, WIDE], ['탭이 있는 배치', mid, MID], ['내려 보는 배치', small, SMALL]] as const)('%s에서 1,000번', (_, first, board) => {
    let now = first;
    let on: Board = board;
    const all = Object.keys(board.rules);
    const names = new Set(all.filter((name) => has(first, name)));
    const shapes = new Set<string>();

    for (let i = 0; i < 1_000; i += 1) {
      const { seats, borders, height } = place(now, on);
      const out = all.filter((name) => !names.has(name));
      const name = seats.length ? pick(pick(seats).group.tabs) : null;
      const border = borders.length ? pick(borders) : null;
      const kind = pick(['drag', 'drag', 'drag in', 'key', 'key', 'remove', 'add', 'border', 'border', 'reset', 'show', 'window'] as const);
      if (kind === 'window') {
        on = { ...board, width: 300 + Math.floor(random() * 1_400), room: 300 + Math.floor(random() * 1_000) };
      } else if (kind === 'border' && border) {
        const to = Math.round(border.min + random() * (border.max - border.min));
        now = resize(now, on, border, to);
        // 끄는 동안에는 창보다 짧아져도 창을 채우지 않는다
        const after = place(now, border.pushes ? { ...on, room: 0 } : on).borders;
        expect(after.find((b) => b.line === border.line && b.path.join() === border.path.join())?.at ?? to).toBe(to);
      } else if (kind === 'reset' && border) {
        now = restore(now, on, border);
      } else if (kind === 'add' && out.length) {
        const more = pick(out);
        now = add(now, on, more, bestPlace(now, on, more));
        names.add(more);
      } else if (kind === 'remove' && name) {
        now = remove(now, on, name);
        names.delete(name);
      } else if (kind === 'key' && name) {
        now = step(now, on, name, pick<Side>(['left', 'right', 'above', 'below']))?.next ?? now;
      } else if (kind === 'show' && name) {
        now = show(now, on.rules, name);
      } else if ((kind === 'drag' && name) || (kind === 'drag in' && out.length)) {
        const what = kind === 'drag' ? name! : pick(out);
        const found = landing(now, on, what, random() * on.width, random() * height);
        if (!found) continue;
        // 미리 보여 준 자리에 그대로 놓이고, 제자리라고 했으면 아무것도 바뀌지 않는다
        expect(place(found.next, on).seats.find((s) => s.group.tabs.includes(what))!.box).toEqual(found.box);
        expect(shape(found.next) === shape(now)).toBe(found.target === null);
        now = found.next;
        names.add(what);
      }
      expect(problems(now, on, names)).toEqual([]);
      shapes.add(shape(now));
    }
    expect(shapes.size).toBeGreaterThan(200);
  }, 30_000);
});

it('옮겼다가 되돌려 놓으면 처음과 같다', () => {
  const away = move(wide, WIDE, 'news', { path: [0, 0, 0], side: 'tab' });
  const back = move(away, WIDE, 'news', { path: [0, 2], side: 'below' });
  expect(place(back, WIDE).seats).toEqual(place(wide, WIDE).seats);
});
