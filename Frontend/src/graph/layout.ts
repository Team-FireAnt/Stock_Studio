import type { GraphNode, NodeType, Relations } from "@/lib/types";
import { codeOf, companyId, type Neighbor } from "./model";

// 지식 그래프의 상자와 선을 어디에 놓을지 셈한다. 서버는 이어진 것만 주고 자리는 화면이 정한다(관계 명세 10절).
// 이슈와 사건은 위, 회사는 양옆, 테마는 아래다. 이슈를 가운데 두면 사건을 아래에 받은 차례대로 늘어놓는다.

export const COMPANY_LIMIT = 9; // FE-GRAPH-01
export const KEYWORD_LIMIT = 14; // FE-GRAPH-04

export interface Point { x: number; y: number }
/** 동그라미면 `r`만, 네모면 `w`와 `h`만 쓴다. */
export type Shape = Point & ({ r: number; w?: undefined; h?: undefined } | { r?: undefined; w: number; h: number });
export type Spot = Shape & { node: GraphNode; neighbor: Neighbor; labelY: number };
export interface PlacedKeyword extends Point { name: string; r: number; partners: string[] }
export interface Placed { center: Shape; spots: Spot[]; keywords: PlacedKeyword[] }

const BOX = { least: 104, most: 184, h: 58, gap: 14 };
const STEP = { ...BOX, gap: 30 }; // 차례대로 늘어놓은 사건 사이에는 화살표가 들어간다
const PILL = { least: 72, most: 200, h: 30, gap: 10 };
const LABEL = 14; // 동그라미에 붙는 이름의 높이
const NAME_GAP = 9;
const TWO_ROWS_FROM = 400; // 이보다 낮은 그림에서는 이슈와 사건을 두 줄로 나누지 않는다
const ON_ONE_SIDE = 5;

export const isBox = (type: NodeType): boolean => type === "event" || type === "issue";

/** 함께 움직인 점수를 원의 반지름으로. 점수가 낮을수록 작다. 모르면 가운데 크기의 점선 원이다. */
export function radiusOf(score: number | null | undefined, scale = 1): number {
  if (score === null || score === undefined) return 15 * scale;
  return (7 + 19 * Math.sqrt(Math.max(0, Math.min(1, score / 0.8)))) * scale;
}

/** 그릴 회사 아홉 곳. 한쪽만 남지 않게 가운데로 오는 화살표와 나가는 화살표에서 번갈아 고르고, 남은 자리에 방향이 없는 것을 넣는다. */
export function pickCompanies(all: Neighbor[], center: string, limit = COMPANY_LIMIT): Neighbor[] {
  if (all.length <= limit) return all;
  const isDirected = ({ edges }: Neighbor) => edges.some((edge) => edge.directed);
  const coming = all.filter((item) => isDirected(item) && sideOf(item, center) !== "right");
  const going = all.filter((item) => sideOf(item, center) === "right");
  const rest = all.filter((item) => !isDirected(item));
  const picked: Neighbor[] = [];
  let lefts = 0;
  while (picked.length < limit && (coming.length || going.length)) {
    const left = coming.length > 0 && (going.length === 0 || lefts * 2 <= picked.length);
    if (left) lefts += 1;
    picked.push((left ? coming : going).shift()!);
  }
  return [...picked, ...rest].slice(0, limit);
}

/** 가운데로 오는 화살표만 있으면 왼쪽, 나가는 화살표만 있으면 오른쪽. 방향이 없거나 서로 주고받으면 null이다. */
function sideOf({ edges }: Neighbor, center: string): "left" | "right" | null {
  const directed = edges.filter((edge) => edge.directed);
  const comes = directed.some((edge) => edge.to === center);
  const goes = directed.some((edge) => edge.from === center);
  return comes === goes ? null : comes ? "left" : "right";
}

/** 그림의 크기에 맞춘 배율. */
export const scaleOf = (width: number, height: number): number => Math.max(0.72, Math.min(1.12, Math.min(width / 700, height / 480)));

export function placeGraph(center: GraphNode, neighbors: Neighbor[], score: (id: string) => number | null, relations: Relations | undefined, width: number, height: number): Placed {
  const scale = scaleOf(width, height);
  const boxes = neighbors.filter((item) => isBox(item.node.type));
  const issues = boxes.filter((item) => item.node.type === "issue");
  const events = boxes.filter((item) => item.node.type === "event");
  const pills = neighbors.filter((item) => item.node.type === "theme");
  const companies = pickCompanies(neighbors.filter((item) => item.node.type === "company"), center.id);
  const above = center.type === "issue" ? [] : center.type === "event" ? [issues] : boxes.length > fitting(width, BOX) && height >= TWO_ROWS_FROM ? [issues, events] : [boxes];
  const below = center.type === "issue" ? boxes : center.type === "event" ? events : [];
  const rows = above.filter((row) => row.length > 0);

  const top = rows.length > 0 ? rows.length * (BOX.h + BOX.gap) + 12 : 6;
  const bottom = height - (below.length > 0 ? BOX.h + 26 : pills.length > 0 ? PILL.h + 24 : 6);
  const middle = { x: width / 2, y: (top + bottom) / 2 };
  const spots = [
    ...rows.flatMap((row, index) => placeRow(row, 6 + BOX.h / 2 + index * (BOX.h + BOX.gap), width, BOX)),
    ...(center.type === "event" ? placeBesides(below, center.id, height - 6 - BOX.h / 2, width) : placeRow(below, height - 6 - BOX.h / 2, width, STEP)),
    ...placeRow(pills, height - 6 - PILL.h / 2, width, PILL),
    ...placeCompanies(companies, center.id, middle, score, width, (bottom - top) / 2, scale),
  ];
  const shape: Shape = center.type === "company" ? { ...middle, r: 40 * scale } : { ...middle, w: Math.min(210, width * 0.42), h: 72 };
  return { center: shape, spots, keywords: placeKeywords(spots, center.id, relations, middle, width, top, bottom, scale) };
}

/** 원의 크기만 바꾼다. 자리는 그대로다. */
export function resized(spot: Spot, score: number | null, scale: number): Spot {
  if (spot.r === undefined) return spot;
  const r = radiusOf(score, scale);
  return { ...spot, r, labelY: spot.labelY < spot.y ? spot.y - r - NAME_GAP : spot.y + r + NAME_GAP };
}

// ------------------------------------------------------------------ 위와 아래의 줄

const boxSpot = (neighbor: Neighbor, x: number, y: number, w: number, h: number): Spot => ({ node: neighbor.node, neighbor, x, y, w, h, labelY: y });

/** 한 줄에 들어가는 수. */
const fitting = (width: number, size: typeof BOX): number => Math.max(1, Math.floor((width - 12 + size.gap) / (size.least + size.gap)));

/** 가운데에 맞춰 한 줄로 놓는다. 다 들어가지 않으면 앞의 것만 남긴다. 차례대로 늘어놓은 사건은 옛것을 뺀다. */
function placeRow(items: Neighbor[], y: number, width: number, size: typeof BOX): Spot[] {
  const room = width - 12;
  const kept = size === STEP ? items.slice(-fitting(width, size)) : items.slice(0, fitting(width, size));
  if (kept.length === 0) return [];
  const each = Math.min(size.most, (room - size.gap * (kept.length - 1)) / kept.length);
  const widths = kept.map((item) => (size === PILL ? Math.min(each, Math.max(size.least, widthOf(`테마 ${item.node.name ?? ""}`) * 13 + 26)) : each));
  let x = (width - widths.reduce((sum, w) => sum + w, 0) - size.gap * (kept.length - 1)) / 2;
  return kept.map((item, index) => {
    const spot = boxSpot(item, x + widths[index] / 2, y, widths[index], size.h);
    x += widths[index] + size.gap;
    return spot;
  });
}

/** 앞의 사건은 왼쪽, 뒤의 사건은 오른쪽이다. */
function placeBesides(items: Neighbor[], center: string, y: number, width: number): Spot[] {
  const before = items.filter((item) => item.edges.some((edge) => edge.to === center));
  const after = items.filter((item) => !before.includes(item));
  const half = width / 2;
  return [
    ...placeRow(before, y, half, BOX),
    ...placeRow(after, y, half, BOX).map((spot) => ({ ...spot, x: spot.x + half })),
  ];
}

// ------------------------------------------------------------------ 양옆의 회사

function placeCompanies(companies: Neighbor[], center: string, middle: Point, score: (id: string) => number | null, width: number, reach: number, scale: number): Spot[] {
  const sides: Record<"left" | "right", Neighbor[]> = { left: [], right: [] };
  const waiting: Neighbor[] = [];
  for (const item of companies) {
    const side = sideOf(item, center);
    if (side && sides[side].length < ON_ONE_SIDE) sides[side].push(item);
    else waiting.push(item);
  }
  // 한쪽으로 정해지지 않은 것과 넘친 것은 빈 쪽에 놓는다. 어느 쪽에 있든 화살표가 방향을 말해 준다.
  for (const item of waiting) sides[sides.left.length <= sides.right.length ? "left" : "right"].push(item);

  const far = Math.min(width * 0.33, 225 * scale);
  return (["left", "right"] as const).flatMap((side) => {
    const list = sides[side];
    const radii = list.map((item) => radiusOf(score(item.node.id), scale));
    const edge = Math.max(0, ...radii) + LABEL + 4; // 끝에 있는 원의 이름까지 그림 안에 들어가게 한다
    const room = Math.max(0, reach - edge);
    const step = list.length > 1 ? Math.min(96 * scale, (room * 2) / (list.length - 1)) : 0;
    // 위아래로 자리가 모자라면 가까운 줄과 먼 줄에 번갈아 놓는다.
    const isTight = radii.some((r, index) => index > 0 && step < r + radii[index - 1] + LABEL + 6);
    return list.map((neighbor, index): Spot => {
      const place = index - (list.length - 1) / 2;
      const y = middle.y + place * step;
      const bend = room > 0 ? Math.abs(y - middle.y) / room : 0;
      const away = far * (1 - 0.14 * bend ** 2) * (isTight && index % 2 === 1 ? 0.58 : 1);
      const r = radii[index];
      return { node: neighbor.node, neighbor, x: middle.x + (side === "left" ? -away : away), y, r, labelY: place < 0 ? y - r - NAME_GAP : y + r + NAME_GAP };
    });
  });
}

// ------------------------------------------------------------------ 공시의 말

/** 이어진 회사 쪽의 바깥 가장자리에 위에서 아래로 놓는다. */
function placeKeywords(spots: Spot[], center: string, relations: Relations | undefined, middle: Point, width: number, top: number, bottom: number, scale: number): PlacedKeyword[] {
  const own = codeOf(center);
  const drawn = new Map(spots.filter((spot) => spot.node.type === "company").map((spot) => [spot.node.id, spot]));
  const wanted: PlacedKeyword[] = [];
  for (const keyword of relations?.keywords ?? []) {
    const partners = [...new Set(keyword.contracts.map((contract) => companyId(contract.from === own ? contract.to : contract.from)))].filter((id) => drawn.has(id));
    if (partners.length === 0) continue;
    const places = partners.map((id) => drawn.get(id)!);
    const pull = places.reduce((sum, spot) => sum + spot.x - middle.x, 0);
    const lefts = wanted.filter((item) => item.x < middle.x).length;
    const isLeft = pull === 0 ? lefts * 2 <= wanted.length : pull < 0;
    const away = Math.min(width / 2 - 16, 225 * scale + 88);
    wanted.push({ name: keyword.name, partners, r: Math.min(10, 6 + partners.length * 1.5) * scale, x: middle.x + (isLeft ? -away : away), y: places.reduce((sum, spot) => sum + spot.y, 0) / places.length });
    if (wanted.length === KEYWORD_LIMIT) break;
  }
  const inside = [top + 14, bottom - 14] as const;
  return [wanted.filter((item) => item.x < middle.x), wanted.filter((item) => item.x > middle.x)].flatMap((side) => {
    const sorted = side.sort((a, b) => a.y - b.y);
    const ys = spreadOut(sorted.map((item) => item.y), Math.min(30, (inside[1] - inside[0]) / Math.max(1, sorted.length - 1)), inside);
    return sorted.map((item, index) => ({ ...item, y: ys[index] }));
  });
}

/** 차례를 지키면서 `gap`만큼은 떨어지게 민다. */
function spreadOut(values: number[], gap: number, [least, most]: readonly [number, number]): number[] {
  const placed = [...values];
  for (let index = 0; index < placed.length; index += 1) placed[index] = Math.max(placed[index], index === 0 ? least : placed[index - 1] + gap);
  for (let index = placed.length - 1; index >= 0; index -= 1) placed[index] = Math.min(placed[index], index === placed.length - 1 ? most : placed[index + 1] - gap);
  return placed;
}

// ------------------------------------------------------------------ 선과 글자

/** `to`를 바라보는 `from`의 가장자리. */
function border(from: Shape, to: Point, gap: number): Point {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy) || 1;
  const reach = from.r !== undefined ? from.r : Math.min(dx ? (from.w / 2 / Math.abs(dx)) * length : Infinity, dy ? (from.h / 2 / Math.abs(dy)) * length : Infinity);
  return { x: from.x + (dx / length) * (reach + gap), y: from.y + (dy / length) * (reach + gap) };
}

export interface Line { x1: number; y1: number; x2: number; y2: number }

/** 가장자리에서 가장자리까지의 선. 화살촉이 있는 쪽은 상자에 묻히지 않게 `gap`만큼 띄운다. */
export function edgeLine(from: Shape, to: Shape, arrows: { start?: boolean; end?: boolean }, gap: number): Line {
  const start = border(from, to, arrows.start ? gap : 0);
  const end = border(to, from, arrows.end ? gap : 0);
  return { x1: start.x, y1: start.y, x2: end.x, y2: end.y };
}

/** 한글과 한자는 한 칸, 라틴 글자와 숫자는 0.6칸으로 본 너비. */
export const widthOf = (text: string): number => [...text].reduce((sum, letter) => sum + (/[ -~]/.test(letter) ? 0.6 : 1), 0);

const ROOM_SLACK = 0.05; // 이름에 꼭 맞춘 너비가 소수점 때문에 모자라지 않게 한다

/** 네모 안의 이름을 줄로 나눈다. 다 들어가지 않으면 끝을 줄인다. `room`은 한 줄에 들어가는 칸의 수다. */
export function splitLines(text: string, room: number, most: number): string[] {
  const lines: string[] = [];
  let rest = text.trim();
  while (rest && lines.length < most) {
    let end = 0;
    let used = 0;
    for (const letter of rest) {
      used += widthOf(letter);
      if (used > room + ROOM_SLACK) break;
      end += letter.length;
    }
    if (end >= rest.length) return [...lines, rest];
    if (lines.length === most - 1) return [...lines, `${rest.slice(0, Math.max(1, end - 1)).trimEnd()}…`];
    const space = rest.slice(0, end + 1).lastIndexOf(" ");
    const cut = space > end / 2 ? space : Math.max(1, end);
    lines.push(rest.slice(0, cut).trimEnd());
    rest = rest.slice(cut).trimStart();
  }
  return lines;
}

/** 가운데 회사의 이름이 원 안에 다 들어가게 글자 크기와 줄을 정한다(FE-GRAPH-03). */
export function fitName(name: string, radius: number): { lines: string[]; size: number } {
  const letters = [...name];
  let best = { lines: [name], size: 0 };
  for (let count = 1; count <= 4; count += 1) {
    const each = widthOf(name) / count;
    const lines: string[] = [];
    let line = "";
    for (const letter of letters) {
      if (line && lines.length < count - 1 && widthOf(line + letter) > each + 0.3) {
        lines.push(line.trim());
        line = "";
      }
      line += letter;
    }
    lines.push(line.trim());
    // 줄마다 원의 그 높이에서 쓸 수 있는 너비를 넘지 않는 가장 큰 글자를 찾는다.
    let size = 15;
    for (; size > 6; size -= 0.5) {
      const step = size * 1.22;
      const fits = lines.every((text, index) => {
        const y = Math.abs((index - (lines.length - 1) / 2) * step) + size * 0.5;
        const half = y >= radius - 3 ? 0 : Math.sqrt((radius - 3) ** 2 - y ** 2);
        return widthOf(text) * size <= half * 2;
      });
      if (fits) break;
    }
    if (size > best.size) best = { lines, size };
  }
  return best;
}
