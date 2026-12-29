import { clamp } from '../number';
import {
  BAR, fills, GAP, gaps, isGroup, minOf, replaceAt, sum, wishOf,
  type Arrangement, type Dir, type Group, type Path, type Rules, type Split, type Tree,
} from './tree';

/** 배치를 펴는 데 필요한 것 */
export interface Board {
  rules: Rules;
  /** 판의 너비(px) */
  width: number;
  /** 창에서 판이 쓸 수 있는 높이(px). 배치가 이보다 길면 화면을 내려 본다 */
  room: number;
}

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}
/** 묶음 하나가 놓인 곳 */
export interface Seat {
  path: Path;
  group: Group;
  box: Box;
  /** 탭을 뺀, 패널이 차지하는 곳 */
  body: Box;
}
/** 끌 수 있는 경계 하나. path 의 줄에서 line 번째 칸의 뒤다 */
export interface Border {
  path: Path;
  line: number;
  dir: Dir;
  /** 틈의 자리 */
  box: Box;
  /** 앞 칸이 끝나는 자리와 끌 수 있는 끝(px). 판의 왼쪽이나 위에서부터 잰다 */
  at: number;
  min: number;
  max: number;
  /** 뒤 칸과 자리를 주고받지 않고, 앞 칸이 길어진 만큼 판이 길어진다 */
  pushes: boolean;
  /** 이 줄의 칸마다 지금 길이(px) */
  sizes: number[];
}
export interface Placed {
  height: number;
  /** 판이 이보다 낮아지지는 않는다 */
  need: number;
  /** 창보다 길어서 내려 본다 */
  long: boolean;
  seats: Seat[];
  borders: Border[];
}

/** 내려 보는 판에서 끌어서 한 칸을 이보다 길게 늘이지는 않는다(px) */
const LONGEST = 1_400;

/** 배치를 판에 편다. 자리마다 정수 px 이고, 틈까지 더하면 판을 빈 곳 없이 채운다 */
export function place({ root, height: least }: Arrangement, { rules, width, room }: Board): Placed {
  const need = Math.round(Math.max(least, minOf(root, 'column', rules)));
  const height = Math.max(room, need);
  const long = need > room;
  const seats: Seat[] = [];
  const borders: Border[] = [];

  function lay(tree: Tree, box: Box, path: Path) {
    if (isGroup(tree)) {
      const bar = tree.tabs.length > 1 ? BAR + GAP : 0;
      seats.push({ path, group: tree, box, body: { ...box, y: box.y + bar, h: box.h - bar } });
      return;
    }
    const across = tree.dir === 'row';
    const cut = (from: number, size: number): Box => (across ? { ...box, x: from, w: size } : { ...box, y: from, h: size });
    const sizes = sizesOf(tree, across ? box.w : box.h, rules);
    const mins = minsOf(tree, rules);
    const spare = (i: number) => Math.max(0, sizes[i]! - mins[i]!);
    const pushes = long && path.length === 0;
    let at = across ? box.x : box.y;
    tree.parts.forEach((part, line) => {
      const size = sizes[line]!;
      lay(part.tree, cut(at, size), [...path, line]);
      at += size;
      if (pushes || line + 1 < sizes.length) {
        borders.push({
          path, line, dir: tree.dir, box: cut(at, GAP), pushes, sizes,
          at, min: at - spare(line), max: at + (pushes ? Math.max(0, LONGEST - size) : spare(line + 1)),
        });
      }
      at += GAP;
    });
  }
  lay(root, { x: 0, y: 0, w: width, h: height }, []);
  return { height, need, long, seats, borders };
}

/** 상자를 그 자리에 놓는 스타일 */
export const frame = ({ x, y, w, h }: Box) => ({ left: x, top: y, width: w, height: h });

const minsOf = ({ dir, parts }: Split, rules: Rules) => parts.map((p) => minOf(p.tree, dir, rules));

/** 줄이 length 만큼 길 때 칸마다의 길이. 틈은 뺀다 */
export function sizesOf(split: Split, length: number, rules: Rules): number[] {
  const mins = minsOf(split, rules);
  const sizes = split.parts.map((p, i) => Math.max(p.size, mins[i]!));
  return share(length - gaps(sizes.length), sizes, mins, takersOf(split, rules));
}

/** 남는 자리를 나눠 갖는 칸들. 채우는 패널이 없는 줄에서는 모두가 나눠 갖는다 */
function takersOf({ dir, parts }: Split, rules: Rules): boolean[] {
  const filling = parts.map((p) => fills(p.tree, dir, rules));
  return filling.includes(true) ? filling : filling.map(() => true);
}

/**
 * 자리를 나눈다. 넉넉하면 남는 것을 takers 가 제 크기에 비례해 나눠 갖고, 모자라면 모두 제 크기에 비례해 줄어든다.
 * 최소까지 줄어든 칸은 거기서 멈추고 나머지가 더 줄어든다. 최소도 다 못 들어가면 최소에 비례해 함께 줄인다.
 */
function share(length: number, sizes: number[], mins: number[], takers: boolean[]): number[] {
  const spare = length - sum(sizes);
  if (spare >= 0) {
    const grown = 1 + spare / sum(sizes.filter((_, i) => takers[i]));
    return whole(sizes.map((size, i) => (takers[i] ? size * grown : size)));
  }
  if (length <= sum(mins)) return whole(mins.map((min) => (min * Math.max(0, length)) / sum(mins)));
  let stuck = sizes.map(() => false);
  for (;;) {
    const open = length - sum(mins.filter((_, i) => stuck[i]));
    const scale = open / sum(sizes.filter((_, i) => !stuck[i]));
    const next = sizes.map((size, i) => stuck[i]! || size * scale < mins[i]!);
    if (next.every((s, i) => s === stuck[i])) return whole(sizes.map((size, i) => (stuck[i] ? mins[i]! : size * scale)));
    stuck = next;
  }
}

/** 정수로 바꾼다. 하나씩 반올림하면 합이 어긋나므로 끝나는 자리를 반올림한다 */
function whole(sizes: number[]): number[] {
  const ends = sizes.map((_, i) => Math.round(sum(sizes.slice(0, i + 1))));
  return ends.map((end, i) => end - (ends[i - 1] ?? 0));
}

// ---- 경계 끌기 ----

/** 경계를 to 까지 옮긴 배치. 다른 줄은 그대로다 */
export function resize(arrangement: Arrangement, { rules }: Board, border: Border, to: number): Arrangement {
  const { line, sizes, pushes } = border;
  const by = clamp(Math.round(to), border.min, border.max) - border.at;
  const next = sizes.map((size, i) => size + (i === line ? by : i === line + 1 && !pushes ? -by : 0));
  return write(arrangement, border, (split) => withSizes(split, pushes ? next : eased(split, sizes, next, rules)));
}

/** 경계 양쪽을 처음 크기로 돌린 배치 */
export function restore(arrangement: Arrangement, { rules }: Board, border: Border): Arrangement {
  const { line, sizes, pushes } = border;
  const touched = (i: number) => i === line || (i === line + 1 && !pushes);
  return write(arrangement, border, (split) =>
    withSizes(split, split.parts.map((p, i) => (touched(i) ? wishOf(p.tree, split.dir, rules) : pushes ? sizes[i]! : p.size))));
}

export const withSizes = (split: Split, sizes: number[]): Split => ({
  ...split,
  parts: split.parts.map((p, i) => ({ ...p, size: sizes[i]! })),
});

function write({ root, height }: Arrangement, { path, pushes }: Border, to: (split: Split) => Split): Arrangement {
  const next = replaceAt(root, path, (tree) => to(tree as Split)) as Split;
  return { root: next, height: pushes ? sum(next.parts.map((p) => p.size)) + gaps(next.parts.length) : height };
}

/**
 * 화면에서 정한 길이 now 를 저장할 크기로 바꾼다. 남는 자리를 받아 늘어나 있던 칸들은 서로의 비율을 지키며 늘어난 만큼 되돌려 적는다.
 * 늘어난 길이를 그대로 적으면 창을 좁혔을 때 그 칸이 버티는 만큼 옆 칸이 줄어든다.
 */
function eased(split: Split, before: number[], now: number[], rules: Rules): number[] {
  const takers = takersOf(split, rules);
  const mins = minsOf(split, rules);
  const ofTakers = (sizes: number[]) => sizes.filter((_, i) => takers[i]);
  const wished = split.parts.map((p, i) => Math.max(p.size, mins[i]!));
  const least = Math.max(...ofTakers(mins.map((min, i) => min / now[i]!))); // 더 줄여 적으면 최소에 걸려 비율이 틀어진다
  const back = Math.min(1, Math.max(least, sum(ofTakers(wished)) / sum(ofTakers(before))));
  return now.map((size, i) => (takers[i] ? size * back : size));
}
