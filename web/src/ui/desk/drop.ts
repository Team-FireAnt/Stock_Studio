import { add, dirOf, fits, has, move, type Side, type Target } from './edit';
import { place, type Board, type Box, type Placed } from './layout';
import { GAP, shapeOf, type Arrangement } from './tree';

/** 판의 가장자리에서 이만큼(px) 안이면 판의 끝에 줄을 통째로 놓는다 */
const EDGE = 14;
/** 경계에서 이만큼(px) 벗어나도 경계를 가리킨 것으로 본다 */
const NEAR = 5;
/** 패널의 가장자리로 보는 폭. 비율이지만 큰 패널에서는 px 로 막는다 */
const SIDE = { part: 0.3, most: 120 };

export interface Landing {
  /** 놓을 곳. 제자리면 null */
  target: Target | null;
  /** 놓으면 이 배치가 된다 */
  next: Arrangement;
  /** 그때 패널이 차지하는 자리 */
  box: Box;
}

const boxOf = (arrangement: Arrangement, board: Board, name: string) =>
  place(arrangement, board).seats.find((s) => s.group.tabs.includes(name))!.box;

/** 판의 (x, y) 에서 패널을 놓으면 어떻게 되는지. 놓을 수 없는 자리면 null */
export function landing(arrangement: Arrangement, board: Board, name: string, x: number, y: number): Landing | null {
  const here = shapeOf(arrangement.root);
  for (const target of targetsAt(place(arrangement, board), name, x, y)) {
    const next = target && (has(arrangement, name) ? move : add)(arrangement, board, name, target);
    if (!next || shapeOf(next.root) === here) return { target: null, next: arrangement, box: boxOf(arrangement, board, name) };
    if (fits(next, arrangement, board)) return { target, next, box: boxOf(next, board, name) };
  }
  return null;
}

/** 그 점이 가리키는 곳들. 앞의 것이 좁아서 안 되면 다음 것을 본다. null 은 제자리다 */
function targetsAt({ height, seats, borders }: Placed, name: string, x: number, y: number): (Target | null)[] {
  const width = Math.max(0, ...seats.map(({ box }) => box.x + box.w));
  const found: (Target | null)[] = [];
  const edge = (side: Side, depth: number) => depth < EDGE && found.push({ path: [], side });
  edge('above', y);
  edge('below', height - y);
  edge('left', x);
  edge('right', width - x);
  for (const { path, line, dir, box } of borders) {
    if (contains(box, x, y, NEAR)) found.push({ path: [...path, line], side: dir === 'row' ? 'right' : 'below' });
  }
  const seat = seats.find((s) => contains(s.box, x, y, GAP / 2)); // 틈은 양쪽이 반씩 갖는다
  if (!seat) return found;
  const { path, group, box } = seat;
  const own = group.tabs.includes(name);
  if (!own || group.tabs.length > 1) found.push(...sidesNear(box, x, y).map((side) => ({ path, side })));
  found.push(own ? null : { path, side: 'tab' });
  return found;
}

const contains = (b: Box, x: number, y: number, by: number) =>
  x >= b.x - by && x < b.x + b.w + by && y >= b.y - by && y < b.y + b.h + by;

/** 그 점이 상자의 어느 가장자리에 가까운지. 가까운 쪽부터 */
function sidesNear(b: Box, x: number, y: number): Side[] {
  const zone = { row: Math.min(b.w * SIDE.part, SIDE.most), column: Math.min(b.h * SIDE.part, SIDE.most) };
  const away: Record<Side, number> = { left: x - b.x, right: b.x + b.w - x, above: y - b.y, below: b.y + b.h - y };
  const depth = (side: Side) => away[side] / zone[dirOf(side)];
  return (Object.keys(away) as Side[]).filter((side) => depth(side) < 1).sort((a, c) => depth(a) - depth(c));
}

/** 처음 크기의 이만큼은 되면 눌리지 않은 것으로 친다 */
const EASY = 0.85;

/**
 * 자리를 고르지 않고 더할 때 놓을 곳. 가장 많이 눌리는 패널이 가장 덜 눌리는 곳이고, 그런 곳이 여럿이면 자리를 가장 적게 차지하는 곳이다.
 * 그래도 같으면 차트는 맨 위, 호가와 주문처럼 키가 큰 것은 차트 바로 아래, 작은 것은 맨 아래에 둔다.
 */
export function bestPlace(arrangement: Arrangement, board: Board, name: string): Target {
  const { rules } = board;
  const weight = (panel: string) => rules[panel]!.fills?.length ?? 0;
  const targets: Target[] = [];
  for (const { path, group } of place(arrangement, board).seats) {
    targets.push({ path, side: weight(name) > weight(group.shown) ? 'above' : 'below' });
    if (weight(name) < 2 && weight(group.shown) < 2) targets.push({ path, side: 'right' }); // 차트는 나란히 놓아 좁히지 않는다
    if (weight(name) > 0 && group.tabs.length > 1) targets.push({ path, side: 'tab' });
  }
  const whole: Target = { path: [], side: weight(name) > 1 ? 'above' : 'below' };
  if (weight(name) === 1) targets.push(whole);
  else targets.unshift(whole);

  const scored = targets.map((target) => {
    const next = add(arrangement, board, name, target);
    const { w, h } = boxOf(next, board, name);
    return { target, ease: fits(next, arrangement, board) ? easeOf(next, board) : 0, area: w * h };
  });
  return scored.sort((a, b) => b.ease - a.ease || a.area - b.area)[0]!.target;
}

/** 가장 많이 눌린 패널이 처음 크기의 얼마인지 */
const easeOf = (arrangement: Arrangement, board: Board) =>
  Math.min(EASY, ...place(arrangement, board).seats.map(({ group, body }) => {
    const [w, h] = board.rules[group.shown]!.first;
    return Math.min(body.w / w, body.h / h);
  }));
