import { place, sizesOf, withSizes, type Board, type Seat } from './layout';
import {
  along, GAP, isGroup, mapGroups, minOf, panelsOf, replaceAt, shapeOf, tidy, treeAt, wishOf,
  type Arrangement, type Dir, type Group, type Part, type Path, type Rules, type Size, type Split, type Tree,
} from './tree';

export type Side = 'left' | 'right' | 'above' | 'below';
/** 놓을 곳. path 의 그쪽 옆이거나, tab 이면 그 묶음 안이다. 빈 path 는 판 전체다 */
export interface Target {
  path: Path;
  side: Side | 'tab';
}

export const dirOf = (side: Side): Dir => (side === 'left' || side === 'right' ? 'row' : 'column');
const isAfter = (side: Side) => side === 'right' || side === 'below';
export const has = ({ root }: Arrangement, name: string) => panelsOf(root).includes(name);

/** 숨은 탭에 있으면 앞으로 꺼낸다 */
export function show(arrangement: Arrangement, rules: Rules, name: string): Arrangement {
  const root = mapGroups(arrangement.root, rules, (group) =>
    group.tabs.includes(name) && group.shown !== name ? { ...group, shown: name } : group);
  return root === arrangement.root ? arrangement : { ...arrangement, root };
}

export const add = (arrangement: Arrangement, board: Board, name: string, target: Target) =>
  edited(arrangement, board, (root) => insert(root, board.rules, name, board.rules[name]!.first, target));

export const remove = (arrangement: Arrangement, board: Board, name: string) =>
  edited(arrangement, board, (root) => mapGroups(root, board.rules, without(name)));

/** 패널이 있던 자리는 비워 두었다가 새 자리에 놓은 뒤에 없앤다. 그래야 target 이 가리키는 곳이 바뀌지 않는다 */
export const move = (arrangement: Arrangement, board: Board, name: string, target: Target) =>
  edited(arrangement, board, (root) => {
    const size = sizeOf(root, board.rules, name);
    return insert(mapGroups(root, board.rules, without(name)), board.rules, name, size, target);
  });

/**
 * 칸을 더하거나 뺀 배치. 창에 맞던 판은 그 안에서 자리를 다시 나누고,
 * 내려 보던 판은 남은 줄을 그대로 둔 채 줄이 늘거나 준 만큼 길어지거나 짧아진다.
 */
function edited(arrangement: Arrangement, board: Board, change: (root: Split) => Split): Arrangement {
  const { rules } = board;
  const { height, long } = place(arrangement, board);
  const from = long ? withSizes(arrangement.root, sizesOf(arrangement.root, height, rules)) : arrangement.root;
  const root = tidy(change(from));
  const all = wishOf(root, 'column', rules);
  return { root, height: long ? all : Math.min(height, all) };
}

const without = (name: string) => (group: Group): Group => {
  const at = group.tabs.indexOf(name);
  if (at < 0) return group;
  const tabs = group.tabs.toSpliced(at, 1);
  return { tabs, shown: group.shown === name ? (tabs[at] ?? tabs.at(-1) ?? '') : group.shown };
};

/** 옮길 때 가져갈 크기. 혼자 쓰던 칸의 길이는 같은 방향의 줄로 옮겨도 그대로다 */
function sizeOf(tree: Tree, rules: Rules, name: string): Size {
  const [w, h] = rules[name]!.first;
  if (isGroup(tree)) return [w, h];
  const { size, tree: inner } = tree.parts.find((p) => panelsOf(p.tree).includes(name))!;
  if (!isGroup(inner)) return sizeOf(inner, rules, name);
  if (inner.tabs.length > 1) return [w, h];
  return tree.dir === 'row' ? [size, h] : [w, size];
}

function insert(root: Split, rules: Rules, name: string, size: Size, { path, side }: Target): Split {
  if (side === 'tab') {
    return replaceAt(root, path, (group) => ({ tabs: [...(group as Group).tabs, name], shown: name })) as Split;
  }
  const dir = dirOf(side);
  const part: Part = { size: along(dir, size), tree: { tabs: [name], shown: name } };
  const around = path.slice(0, -1);
  const index = path.at(-1);
  if (index !== undefined && (treeAt(root, around) as Split).dir === dir) {
    return replaceAt(root, around, (tree) => {
      const { parts } = tree as Split;
      return { dir, parts: parts.toSpliced(isAfter(side) ? index + 1 : index, 0, part) };
    }) as Split;
  }
  // 줄의 방향이 다르면 그 자리를 새 줄로 바꾸고 둘을 나란히 놓는다
  const next = replaceAt(root, path, (tree) => {
    const old: Part = { size: wishOf(tree, dir, rules), tree };
    return { dir, parts: isAfter(side) ? [old, part] : [part, old] };
  }) as Split;
  return next.dir === 'column' ? next : { dir: 'column', parts: [{ size: wishOf(next, 'column', rules), tree: next }] };
}

/** 이 배치로 바꿔도 되는지. 패널이 최소 너비보다 좁아지면 안 된다. 이미 그런 판이라면 더 나빠지지만 않으면 된다 */
export const fits = (next: Arrangement, now: Arrangement, { rules, width }: Board) =>
  minOf(next.root, 'row', rules) <= Math.max(width, minOf(now.root, 'row', rules));

// ---- 화살표 키로 옮기기 ----

export interface Step {
  next: Arrangement;
  /** out 탭에서 나와 그 옆에 놓였다, past 이웃과 자리를 바꿨다, edge 판의 끝에서 줄 하나를 통째로 차지했다, tab 이웃의 탭이 됐다 */
  how: 'out' | 'past' | 'edge' | 'tab';
  /** 자리를 바꾸거나 함께 쓰게 된 이웃 */
  past: string[];
}

/** 그쪽 이웃을 지나 한 번 옮긴다. 더 갈 곳이 없거나 자리가 좁으면 null 이다 */
export function step(arrangement: Arrangement, board: Board, name: string, side: Side): Step | null {
  const done = stepped(arrangement, board, name, side);
  const stays = shapeOf(done.next.root) === shapeOf(arrangement.root);
  return stays || !fits(done.next, arrangement, board) ? null : done;
}

/** 그쪽 이웃과 한자리를 쓰는 탭이 된다. 이웃이 없거나 자리가 좁으면 null 이다 */
export function join(arrangement: Arrangement, board: Board, name: string, side: Side): Step | null {
  const { seats } = place(arrangement, board);
  const other = neighbor(seats, seatOf(seats, name), side);
  if (!other) return null;
  const next = move(arrangement, board, name, { path: other.path, side: 'tab' });
  return fits(next, arrangement, board) ? { next, how: 'tab', past: other.group.tabs } : null;
}

const seatOf = (seats: Seat[], name: string) => seats.find((s) => s.group.tabs.includes(name))!;

function stepped(arrangement: Arrangement, board: Board, name: string, side: Side): Step {
  const { seats } = place(arrangement, board);
  const seat = seatOf(seats, name);
  const { path, group } = seat;
  if (group.tabs.length > 1) return { next: move(arrangement, board, name, { path, side }), how: 'out', past: [] };

  // 같은 줄에 이웃한 칸이 있으면 칸의 순서를 바꾼다. 크기도 따라간다
  const around = path.slice(0, -1);
  const { dir, parts } = treeAt(arrangement.root, around) as Split;
  const from = path.at(-1)!;
  const to = isAfter(side) ? from + 1 : from - 1;
  if (dir === dirOf(side) && parts[to]) {
    const swapped = (tree: Tree): Split => {
      const old = (tree as Split).parts;
      return { dir, parts: old.with(from, old[to]!).with(to, old[from]!) };
    };
    const next = edited(arrangement, board, (root) => replaceAt(root, around, swapped) as Split);
    return { next, how: 'past', past: panelsOf(parts[to].tree) };
  }
  // 다른 줄에 있는 이웃과는 묶음끼리 자리를 맞바꾼다
  const other = neighbor(seats, seat, side)?.group;
  if (other) {
    const next = edited(arrangement, board, (root) =>
      mapGroups(root, board.rules, (g) => (g === group ? other : g === other ? group : g)));
    return { next, how: 'past', past: other.tabs };
  }
  return { next: move(arrangement, board, name, { path: [], side }), how: 'edge', past: [] };
}

/** 그쪽에 바로 붙어 있는 묶음. 여럿이면 가장 길게 맞닿은 것이다 */
function neighbor(seats: Seat[], { box: a }: Seat, side: Side): Seat | undefined {
  const touches = ({ box: b }: Seat) => ({
    left: b.x + b.w + GAP === a.x,
    right: a.x + a.w + GAP === b.x,
    above: b.y + b.h + GAP === a.y,
    below: a.y + a.h + GAP === b.y,
  })[side];
  const shared = ({ box: b }: Seat) => (dirOf(side) === 'row'
    ? Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
    : Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  return seats.filter((s) => touches(s) && shared(s) > 0).sort((s, t) => shared(t) - shared(s))[0];
}
