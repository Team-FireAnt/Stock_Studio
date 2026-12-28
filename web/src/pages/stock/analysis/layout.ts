import type { GraphEdge, GraphNode } from '../../../api/types';
import { clamp } from '../../../ui/number';
import type { Group, Parts } from './parts';
import { aboutOf } from './words';

/**
 * 그림의 자리를 정한다. 같은 그래프와 같은 크기면 언제나 같은 그림이 나온다.
 *
 * 세 줄로 세운다. 왼쪽은 납품하는 회사, 오른쪽은 납품받는 회사, 가운데 줄은 위에서부터 테마, 보고 있는 종목, 시장, 공시와 뉴스다.
 * 테마만 같은 종목은 더 짧은 쪽에 붙인다. 선은 줄 사이의 빈 곳으로만 지나가므로 상자나 글자를 가리지 않는다.
 * 회사와 테마의 이름은 자르지 않는다. 등락률과 나란히 적을 자리가 없으면 등락률을 모두 아랫줄로 내리고,
 * 그래도 안 들어가면 줄을 나누고 상자를 그만큼 높인다.
 */
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}
export interface Line {
  edge: GraphEdge;
  path: string;
  /** 화살촉. 납품받는 쪽에만 있다 */
  head?: string;
}
export interface Layout {
  /** 이만큼 키워서 보여 준다. 아래의 자리와 크기는 모두 키우기 전의 값이다 */
  zoom: number;
  width: number;
  height: number;
  boxes: Map<string, Box>;
  headings: (Box & { text: string })[];
  lines: Line[];
  /** 등락률을 이름 옆이 아니라 아랫줄에 적는다 */
  low: boolean;
  /** 이름 때문에 늘어난 줄의 수 */
  wraps: number;
  /** 늘어난 줄과 잘린 설명을 더한 수. 적을수록 읽기 쉽다 */
  crowd: number;
}
/** 글자를 한 줄로 썼을 때의 폭(px) */
export type WidthOf = (text: string, px: number, weight: number) => number;

/** 이보다 좁으면 이름이 여러 줄로 나뉘어서 그림 대신 목록을 보여 준다 */
export const MIN_WIDTH = 460;

const PAD = 10;
/** 이름이 한 줄일 때 상자의 높이와, 한 줄이 늘 때마다 더하는 높이. 글자의 줄 높이는 Map.module.css 와 같다 */
const HEIGHT = { heading: 18, node: 40, child: 40, center: 68 };
const LINE = { heading: 18, node: 18, child: 18, center: 24 };
/** 이름 말고 상자의 폭을 쓰는 것: 좌우 여백과 등락률. 보고 있는 종목은 등락률이 아랫줄에 있다 */
const SIDES = { heading: 0, node: 16, child: 16, center: 28 };
const CHANGE = 57;
/** 이름의 글자 크기. 그림을 키워도 화면에서 16px 을 넘지 않는다 */
const NAME = { least: 14, most: 16 };
export const nameSize = (zoom: number) => Math.min(NAME.least, NAME.most / zoom);
/** 공시와 뉴스의 제목은 길어서 두 줄까지만 보여 준다 */
const TITLE_LINES = 2;
const ZOOMS = [1.25, 1.2, 1.15, 1.1, 1.05];
/** 위아래 상자 사이. 자리가 남으면 이만큼까지 벌린다 */
const GAP = { min: 4, max: 12 };
/** 보고 있는 종목과 그 위아래 사이 */
const APART = 26;
/** 묶음과 묶음 사이에 더 띄우는 만큼 */
const BREAK = 10;
/** 딸린 상자를 들여 놓는 폭. 이 안에 이음선이 지나간다 */
const INDENT = 18;
const ARROW = 7;

/** 자리가 남으면 키운다. minHeight 가 0 이면 높이에 제한이 없는 자리다. 키워서 스크롤이 생기거나 더 나뉘고 잘리는 글자가 생기면 덜 키운다 */
export function layout(parts: Parts, width: number, minHeight: number, widthOf: WidthOf): Layout {
  const plain = fit(parts, width, minHeight, widthOf, 1);
  for (const zoom of ZOOMS) {
    const room = minHeight ? Math.floor(minHeight / zoom) : Infinity;
    if (width / zoom < MIN_WIDTH) continue;
    const large = fit(parts, Math.floor(width / zoom), minHeight ? room : 0, widthOf, zoom);
    if (large.height <= room && large.crowd <= plain.crowd) return large;
  }
  return plain;
}

/** 이름이 한 줄에 안 들어가면 등락률을 아랫줄로 내려 본다 */
function fit(...input: [parts: Parts, width: number, minHeight: number, widthOf: WidthOf, zoom: number]): Layout {
  const beside = draw(false, ...input);
  return beside.wraps ? draw(true, ...input) : beside;
}

function draw(low: boolean, parts: Parts, width: number, minHeight: number, widthOf: WidthOf, zoom: number): Layout {
  const rows = splitSides(parts);
  const at = columns(width, rows);
  let wraps = 0;
  let cuts = 0;
  const sized = (items: Item[], w: number) =>
    new Column(items.map((item) => {
      const { lines, cut } = fill(item, item.kind === 'child' ? w - INDENT : w, { parts, widthOf, zoom, low });
      if (item.kind === 'child' ? item.node.kind !== 'event' : item.kind === 'node') wraps += lines - 1;
      cuts += Number(cut);
      return { ...item, h: HEIGHT[item.kind] + (lines - 1) * LINE[item.kind] };
    }));
  const sides = rows.map((items) => sized(items, at.side));
  const middle = sized(middleRows(parts), at.middle);
  const height = Math.max(minHeight, ...[...sides, middle].map((s) => s.need(GAP.min) + PAD * 2));

  const boxes = new Map<string, Box>();
  const headings: Layout['headings'] = [];
  const put = (column: Column, x: number, w: number, topOf: (gap: number) => number) => {
    const gap = column.gapFor(height - PAD * 2);
    for (const { item, y } of column.place(topOf(gap), gap)) {
      const box = { x, y, w, h: item.h };
      if (item.kind === 'heading') headings.push({ ...box, text: item.text });
      else boxes.set(item.node.id, item.kind === 'child' ? { ...box, x: x + INDENT, w: w - INDENT } : box);
    }
  };
  sides.forEach((side, i) => put(side, i === 0 ? at.left : at.right, at.side, (gap) => (height - side.need(gap)) / 2));
  // 보고 있는 종목은 가운데 높이에 두되, 위나 아래가 모자라면 비켜 준다
  put(middle, at.center, at.middle, (gap) => {
    const { y, item } = middle.place(0, gap).find((row) => row.item.kind === 'center')!;
    return clamp((height - item.h) / 2 - y, PAD, height - PAD - middle.need(gap));
  });

  return { zoom, width, height, boxes, headings, lines: lines(parts, boxes), low, wraps, crowd: wraps + cuts };
}

// ---- 줄 ----------------------------------------------------------------------

type Item = { kind: 'heading'; text: string } | { kind: 'node' | 'child' | 'center'; node: GraphNode };
type Sized = Item & { h: number };

/** 위에서 아래로 쌓은 것. 필요한 높이는 사이를 얼마나 띄우는지에 따라 다르다 */
class Column {
  constructor(readonly items: Sized[]) {}

  place(top: number, gap: number): { item: Sized; y: number }[] {
    let y = top;
    return this.items.map((item, i) => {
      const before = this.items[i - 1];
      if (before) y += before.h + space(before, item, gap);
      return { item, y };
    });
  }
  need(gap: number): number {
    const last = this.place(0, gap).at(-1);
    return last ? last.y + last.item.h : 0;
  }
  /** 이 높이에 들어가는 만큼만 벌린다 */
  gapFor(height: number): number {
    const loose = this.need(1) - this.need(0);
    return loose ? clamp((height - this.need(0)) / loose, GAP.min, GAP.max) : GAP.min;
  }
}

function space(before: Item, item: Item, gap: number): number {
  if (before.kind === 'center' || item.kind === 'center') return APART;
  if (before.kind === 'heading' || (before.kind === 'node' && item.kind === 'child')) return GAP.min;
  return item.kind === 'heading' ? gap + BREAK : gap;
}

const child = (node: GraphNode): Item => ({ kind: 'child', node });

const middleRows = ({ center, themes, markets, events }: Parts): Item[] => [
  ...themes.map(child), { kind: 'center', node: center },
  ...markets.map(child), ...(events.get(center.id) ?? []).map(child),
];

/** 왼쪽 줄과 오른쪽 줄 */
function splitSides({ suppliers, customers, peers, events }: Parts): [Item[], Item[]] {
  const rows = ({ title, nodes }: Group): Item[] =>
    nodes.length === 0 ? [] : [
      { kind: 'heading', text: title },
      ...nodes.flatMap((node): Item[] => [{ kind: 'node', node }, ...(events.get(node.id) ?? []).map(child)]),
    ];
  const left = rows(suppliers);
  const right = rows(customers);
  for (const group of peers) (left.length < right.length ? left : right).push(...rows(group));
  return [left, right];
}

/** 줄의 너비와 자리. 넓으면 선이 지나는 사이를 더 벌리고, 비어 있는 줄은 빼서 남은 것이 가운데로 온다 */
function columns(width: number, sides: [Item[], Item[]]) {
  const count = sides.filter((s) => s.length > 0).length;
  const middle = clamp(Math.round(width * 0.3), 150, 220);
  const least = clamp(Math.round(width * 0.08), 48, 90);
  const side = count ? Math.min(200, Math.floor((width - middle) / count - least)) : 0;
  const lane = count ? Math.min(150, (width - middle) / count - side) : 0;
  const left = (width - middle - count * (side + lane)) / 2;
  const center = left + (sides[0].length > 0 ? side + lane : 0);
  return { left, center, right: center + middle + lane, side, middle };
}

// ---- 글자 --------------------------------------------------------------------

/** 이름이 몇 줄이 되는지, 다 보여 주지 못하는 글자가 있는지 */
function fill(
  item: Item, w: number, { parts, widthOf, zoom, low }: { parts: Parts; widthOf: WidthOf; zoom: number; low: boolean },
): { lines: number; cut: boolean } {
  const room = w - SIDES[item.kind];
  if (item.kind === 'heading') return { lines: linesOf(item.text, room, (t) => widthOf(t, 12, 600)), cut: false };
  const { node } = item;
  if (item.kind === 'center') return { lines: linesOf(node.name, room, (t) => widthOf(t, 16, 700)), cut: false };
  const event = node.kind === 'event';
  const lines = linesOf(node.name, event || low ? room : room - CHANGE, (t) => widthOf(t, nameSize(zoom), 600));
  const cut = widthOf(aboutOf(parts, node), 11, 400) > (low && !event ? room - CHANGE : room);
  return event ? { lines: Math.min(lines, TITLE_LINES), cut: cut || lines > TITLE_LINES } : { lines, cut };
}

/** 브라우저처럼 한글은 글자마다, 나머지는 낱말마다 줄을 나눈다. 재는 값이 조금 달라도 넘치지 않게 여유를 둔다 */
export function linesOf(text: string, room: number, widthOf: (text: string) => number): number {
  let lines = 1;
  let line = '';
  for (const piece of text.match(/[^\s가-힣]*[가-힣][^\s가-힣A-Za-z0-9]*|\S+|\s+/g) ?? []) {
    if (line.trim() && widthOf((line + piece).trimEnd()) > room * 0.98) {
      lines += 1;
      line = piece.trimStart();
    } else line += piece;
  }
  return lines;
}

// ---- 선 ----------------------------------------------------------------------

function lines({ center, edges }: Parts, boxes: Map<string, Box>): Line[] {
  const middle = boxes.get(center.id)!;
  return edges.flatMap((edge): Line[] => {
    const from = boxes.get(edge.from);
    const to = boxes.get(edge.to);
    if (!from || !to) return [];
    if (edge.kind === 'supplies') return [{ edge, ...supply(from, to, spread(edge, edges)) }];
    if (edge.kind === 'event') return [{ edge, path: elbow(to, from) }];
    return [{ edge, path: from === middle ? elbow(from, to) : across(from, to, middle) }];
  });
}

const midY = (b: Box) => b.y + b.h / 2;
const n = (v: number) => Math.round(v * 10) / 10;

/** 두 회사가 여러 가지를 납품하면 선이 겹치지 않게 위아래로 벌린다 */
function spread(edge: GraphEdge, edges: readonly GraphEdge[]): number {
  const ends = [edge.from, edge.to];
  const same = edges.filter((e) => e.kind === 'supplies' && ends.includes(e.from) && ends.includes(e.to));
  return (same.indexOf(edge) - (same.length - 1) / 2) * 9;
}

/** 파는 회사에서 사는 회사로 */
function supply(from: Box, to: Box, shift: number): Pick<Line, 'path' | 'head'> {
  const dir = from.x < to.x ? 1 : -1;
  const start = dir > 0 ? from.x + from.w : from.x;
  const tip = dir > 0 ? to.x : to.x + to.w;
  const y = midY(to) + shift;
  return {
    path: curve(start, midY(from) + shift, tip - dir * ARROW, y),
    head: `M${n(tip)} ${n(y)}l${-dir * ARROW} -4v8z`,
  };
}

/** 옆줄의 종목에서 가운데 줄의 테마로. 가운데 줄에 닿기 전에 높이를 맞춰서 다른 상자를 지나지 않는다 */
function across(stock: Box, theme: Box, middle: Box): string {
  const y = midY(theme);
  return stock.x < theme.x
    ? `${curve(stock.x + stock.w, midY(stock), middle.x, y)}H${n(theme.x)}`
    : curve(stock.x, midY(stock), theme.x + theme.w, y);
}

function curve(x1: number, y1: number, x2: number, y2: number): string {
  const m = n((x1 + x2) / 2);
  return `M${n(x1)} ${n(y1)}C${m} ${n(y1)} ${m} ${n(y2)} ${n(x2)} ${n(y2)}`;
}

/** 같은 줄에서 위나 아래에 딸린 상자로. 들여 놓은 자리를 따라가다 옆으로 꺾는다 */
function elbow(owner: Box, item: Box): string {
  const x = owner.x + INDENT / 2;
  const y = midY(item);
  const [start, dir] = item.y > owner.y ? [owner.y + owner.h, 1] : [owner.y, -1];
  return `M${n(x)} ${n(start)}V${n(y - dir * 8)}Q${n(x)} ${n(y)} ${n(x + 8)} ${n(y)}H${n(item.x)}`;
}
