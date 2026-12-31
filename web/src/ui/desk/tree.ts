/**
 * 패널을 나눠 놓는 판. 그리는 일은 Desk.tsx 가 하고 여기서는 계산만 한다.
 *
 * 배치는 나무 모양이다. 줄은 칸을 가로나 세로로 늘어놓고, 칸에는 묶음이나 다른 방향의 줄이 들어간다.
 * 묶음은 한 자리를 함께 쓰는 패널들이고, 둘 이상이면 탭으로 골라 본다.
 * 맨 바깥은 언제나 세로줄이다. 그래서 판의 맨 위나 맨 아래에 줄 하나를 통째로 더할 수 있고, 패널을 모두 빼면 칸이 없는 줄이 된다.
 */

/** 칸 사이의 틈(px) */
export const GAP = 8;
/** 탭의 높이(px) */
export const BAR = 40;

/** row 는 칸을 왼쪽에서 오른쪽으로, column 은 위에서 아래로 놓는다 */
export type Dir = 'row' | 'column';

export interface Group {
  tabs: string[];
  /** 지금 앞에 보이는 패널 */
  shown: string;
}
/** 줄에 놓인 칸 하나. size 는 줄을 따라 이만큼은 갖고 싶다는 길이(px)다. 실제 길이는 놓을 자리를 보고 layout.ts 가 정한다 */
export interface Part {
  size: number;
  tree: Tree;
}
export interface Split {
  dir: Dir;
  parts: Part[];
}
export type Tree = Group | Split;

export interface Arrangement {
  root: Split;
  /** 판이 적어도 이만큼은 높다(px). 창이 더 낮으면 화면을 내려 본다 */
  height: number;
}

/** 나무에서의 자리. 맨 바깥 줄에서부터 몇 번째 칸으로 들어가는지 적는다 */
export type Path = readonly number[];

/** 너비와 높이(px) */
export type Size = readonly [w: number, h: number];

/** 패널마다 계산에 필요한 것 */
export interface Rule {
  /** 화면에서 부르는 이름 */
  label: string;
  /** 이보다 작아지지 않는다. 창이 너무 좁을 때만 어쩔 수 없이 줄어든다 */
  min: Size;
  /** 처음 놓일 때의 크기 */
  first: Size;
  /** 이 방향으로 늘어놓은 줄에서는 남는 자리를 채운다 */
  fills?: readonly Dir[];
}
export type Rules = Readonly<Record<string, Rule>>;

export const isGroup = (tree: Tree): tree is Group => 'tabs' in tree;
export const groupsOf = (tree: Tree): Group[] => (isGroup(tree) ? [tree] : tree.parts.flatMap((p) => groupsOf(p.tree)));
export const panelsOf = (tree: Tree): string[] => groupsOf(tree).flatMap((group) => group.tabs);
export const sum = (list: readonly number[]) => list.reduce((a, b) => a + b, 0);
export const gaps = (count: number) => GAP * Math.max(0, count - 1);
export const along = (dir: Dir, [w, h]: Size) => (dir === 'row' ? w : h);

// ---- 처음 배치를 이름만으로 적기 ----

const toTree = (item: string | Tree): Tree => (typeof item === 'string' ? { tabs: [item], shown: item } : item);
const split = (dir: Dir) => (...items: (string | Tree)[]): Split => ({
  dir,
  parts: items.map((item) => ({ size: 0, tree: toTree(item) })),
});
export const row = split('row');
export const column = split('column');
export const tabbed = (names: string[], shown: string): Group => ({ tabs: names, shown });

/** 이름만 적은 배치에 패널마다의 처음 크기를 채운다 */
export function arrange(root: Split, rules: Rules): Arrangement {
  const sized = (tree: Tree): Tree => {
    if (isGroup(tree)) return tree;
    const parts = tree.parts.map((p) => {
      const inner = sized(p.tree);
      return { size: wishOf(inner, tree.dir, rules), tree: inner };
    });
    return { ...tree, parts };
  };
  const full = sized(root) as Split;
  return { root: full, height: wishOf(full, 'column', rules) };
}

// ---- 한 방향으로 잰 길이 ----

const ofGroup = (group: Group, dir: Dir, rules: Rules, kind: 'min' | 'first') => {
  const bar = dir === 'column' && group.tabs.length > 1 ? BAR + GAP : 0;
  return Math.max(0, ...group.tabs.map((name) => along(dir, rules[name]![kind]))) + bar;
};

/** 이 방향으로 적어도 필요한 길이 */
export function minOf(tree: Tree, dir: Dir, rules: Rules): number {
  if (isGroup(tree)) return ofGroup(tree, dir, rules, 'min');
  const each = tree.parts.map((p) => minOf(p.tree, dir, rules));
  return tree.dir === dir ? sum(each) + gaps(each.length) : Math.max(0, ...each);
}

/** 이 방향으로 갖고 싶은 길이 */
export function wishOf(tree: Tree, dir: Dir, rules: Rules): number {
  if (isGroup(tree)) return ofGroup(tree, dir, rules, 'first');
  if (tree.dir === dir) return sum(tree.parts.map((p) => p.size)) + gaps(tree.parts.length);
  return Math.max(0, ...tree.parts.map((p) => wishOf(p.tree, dir, rules)));
}

/** 이 방향의 줄에서 남는 자리를 채우는지. 그런 패널이 하나라도 들어 있으면 그렇다 */
export const fills = (tree: Tree, dir: Dir, rules: Rules): boolean =>
  panelsOf(tree).some((name) => rules[name]!.fills?.includes(dir));

// ---- 찾고 고치기 ----

export const treeAt = (root: Tree, path: Path): Tree => path.reduce((tree, i) => (tree as Split).parts[i]!.tree, root);

export function replaceAt(tree: Tree, [index, ...rest]: Path, to: (tree: Tree) => Tree): Tree {
  if (index === undefined) return to(tree);
  const { dir, parts } = tree as Split;
  return { dir, parts: parts.map((p, i) => (i === index ? { ...p, tree: replaceAt(p.tree, rest, to) } : p)) };
}

/** 묶음마다 바꾼다. 칸에 든 것이 전보다 자리를 덜 바라게 되면 칸도 그만큼 줄인다 */
export function mapGroups<T extends Tree>(tree: T, rules: Rules, to: (group: Group) => Group): T {
  if (isGroup(tree)) return to(tree) as T;
  const { dir, parts } = tree as Split;
  const next = parts.map((part) => {
    const inner = mapGroups(part.tree, rules, to);
    if (inner === part.tree) return part;
    const wish = wishOf(inner, dir, rules);
    return { size: wish < wishOf(part.tree, dir, rules) ? Math.min(part.size, wish) : part.size, tree: inner };
  });
  return (next.every((part, i) => part === parts[i]) ? tree : { dir, parts: next }) as T;
}

/** 빈 묶음을 없애고, 칸이 하나뿐인 줄과 같은 방향으로 겹친 줄을 편다 */
export const tidy = (root: Split): Split => ({ dir: root.dir, parts: tidyParts(root) });

function tidyParts({ dir, parts }: Split): Part[] {
  return parts.flatMap(({ size, tree }): Part[] => {
    const kept = tidyTree(tree);
    if (!kept) return [];
    if (isGroup(kept) || kept.dir !== dir) return [{ size, tree: kept }];
    const scale = (size - gaps(kept.parts.length)) / sum(kept.parts.map((p) => p.size));
    return kept.parts.map((p) => ({ ...p, size: p.size * scale }));
  });
}
function tidyTree(tree: Tree): Tree | null {
  if (isGroup(tree)) return tree.tabs.length > 0 ? tree : null;
  const parts = tidyParts(tree);
  return parts.length > 1 ? { dir: tree.dir, parts } : (parts[0]?.tree ?? null);
}

/** 크기와 보이는 탭을 뺀 모양. 두 배치에서 패널이 같은 자리에 있는지 견준다 */
export const shapeOf = (tree: Tree): string =>
  isGroup(tree) ? tree.tabs.join('+') : `${tree.dir}(${tree.parts.map((p) => shapeOf(p.tree)).join(' ')})`;

/** 저장해 둔 것이 지금 있는 패널들로 만든 배치인지 */
export function isArrangement(v: unknown, rules: Rules): v is Arrangement {
  const seen = new Set<unknown>();
  const known = (name: unknown) => typeof name === 'string' && Object.hasOwn(rules, name) && !seen.has(name) && !!seen.add(name);
  const long = (n: unknown) => typeof n === 'number' && Number.isFinite(n) && n >= 0;
  const isPart = (p: Partial<Part> | null, dir: Dir) => long(p?.size) && isTree(p!.tree, dir);
  /** around 는 이것을 담은 줄의 방향이다. 같은 방향이 겹치는 일은 없다 */
  function isTree(t: Partial<Group & Split> | null | undefined, around: Dir): boolean {
    if (Array.isArray(t?.tabs)) return t.tabs.length > 0 && t.tabs.every(known) && t.tabs.includes(t.shown!);
    const { dir, parts } = t ?? {};
    return (dir === 'row' || dir === 'column') && dir !== around
      && Array.isArray(parts) && parts.length > 1 && parts.every((p) => isPart(p, dir));
  }
  const { root, height } = (v ?? {}) as Partial<Arrangement>;
  return long(height) && root?.dir === 'column' && Array.isArray(root.parts) && root.parts.every((p) => isPart(p, 'column'));
}
