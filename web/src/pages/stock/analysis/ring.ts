import type { GraphEdge, GraphKeyword, GraphNode } from '../../../api/types';
import { keywordsBetween, pairWith } from './coMoves';
import type { Parts } from './parts';

/** 그림을 그리는 데 필요한 가장 좁은 폭. 이보다 좁으면 목록을 보여 준다 */
export const MIN_WIDTH = 440;
/** 한 그림에 놓는 키워드의 수. 계약이 많은 것부터 놓는다 */
const WORDS = 14;
/** 키워드의 작은 원. 계약이 많을수록 조금 크다 */
export const wordRadius = (contracts: number) => Math.min(10, 5 + contracts);

export interface Spot {
  x: number;
  y: number;
  r: number;
}
/** 가운데 회사와 납품으로 이어진 회사 하나 */
export interface Partner extends Spot {
  node: GraphNode;
  /** 가운데 회사에 납품하는 쪽인지 */
  sells: boolean;
  edge: GraphEdge;
  /** 하루 등락률이 비슷한 정도. 모르면 null */
  score: number | null;
  words: string[];
  /** 가운데에서 본 방향(라디안) */
  t: number;
  /** 이름을 동그라미 위에 적는지 */
  above: boolean;
}
/** 공시에 적힌 말 하나. 그 말이 적힌 계약의 회사들과 선으로 잇는다 */
export interface Word extends GraphKeyword {
  of: Partner[];
  x: number;
  y: number;
  r: number;
  t: number;
}
/** 글자 하나의 폭을 글자 크기로 나눈 어림. 한글과 한자는 1, 영문과 숫자는 0.62 이다 */
const wide = (name: string) => [...name].reduce((sum, ch) => sum + (ch > '\u2e7f' ? 1 : 0.62), 0);

/**
 * 가운데 원 안에 이름을 넣을 상자와 글자 크기. 한 줄로 들어가면 원의 가운데 폭을 다 써서 한 줄로 적는다.
 * 아니면 원에 들어가는 정사각형 안에서 여러 줄로 접고, 다 들어가는 가장 큰 글자를 고른다. 아주 긴 이름은 가장 작은 글자로 적는다.
 */
export function centerLabel(name: string, r: number): { side: number; font: number } {
  // 한 줄일 때: 글자 높이만큼 위아래로 벗어난 자리의 원의 폭
  const across = (font: number) => Math.floor(2 * Math.sqrt(Math.max(0, r * r - (font * 0.65) ** 2))) - 8;
  const line = [14, 13, 12, 11].find((font) => wide(name) * font <= across(font));
  if (line) return { side: across(line), font: line };
  const side = Math.floor(r * Math.SQRT2) - 4;
  const fits = (font: number) => Math.ceil((wide(name) * font) / side) * Math.ceil(font * 1.25) <= side;
  return { side, font: [14, 13, 12, 11, 10].find(fits) ?? 9 };
}

export interface Orbit {
  width: number;
  height: number;
  center: Spot;
  partners: Partner[];
  words: Word[];
  /** 납품 선. 화살표의 끝이 사는 회사를 가리킨다 */
  arrows: { id: string; partner: Partner; line: [number, number, number, number]; head: string }[];
}

/** 키워드의 원을 한 번에 옮기는 거리와, 한쪽으로 옮겨 보는 횟수 */
const SLIDE = 8;
const SLIDES = 14;

/** [왼쪽, 위, 오른쪽, 아래] */
type Box = [number, number, number, number];
/** 그림의 왼쪽 위에 놓이는, 지나온 그래프를 오가는 화살표의 자리 */
const ARROWS: Box = [0, 0, 72, 40];
const overlaps = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
const boxOf = ({ x, y, r }: Spot): Box => [x - r, y - r, x + r, y + r];
/** 이름이 적히는 자리. 글자 하나를 13px 로 어림한다 */
export const nameY = (p: Pick<Partner, 'y' | 'r' | 'above'>) => (p.above ? p.y - p.r - 9 : p.y + p.r + 17);
const nameBox = (p: Partner): Box => {
  const half = (p.node.name.length * 13) / 2;
  return [p.x - half, nameY(p) - 13, p.x + half, nameY(p) + 4];
};

const clamp = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v));
/** 등락이 비슷할수록 동그라미가 크다. 모르는 회사는 한 가지 크기다 */
export const radiusOf = (score: number | null) => (score === null ? 20 : 9 + 48 * Math.max(0, score));

/**
 * 가운데 회사를 한가운데에 두고 이어진 회사를 둘레에 놓는다. 양쪽이 다 있으면 납품하는 회사는 왼쪽, 납품받는 회사는 오른쪽이다.
 * 같은 키워드의 회사끼리 붙여 놓고, 키워드는 그 회사들의 바깥쪽에 작은 원으로 놓는다.
 */
export function orbitOf(parts: Parts, width: number, height: number): Orbit {
  const k = clamp(Math.min(width / 1000, height / 640), 0.6, 1);
  // 자리와 크기를 픽셀에 맞춘다. 반 픽셀에 걸치면 글자와 선이 번져 보인다
  const center: Spot = { x: Math.round(width / 2), y: Math.round(height / 2), r: Math.round(62 * k) };
  const made = (node: GraphNode, sells: boolean): Partner[] => {
    const edge = parts.edges.find((e) => e.kind === 'supplies' && (sells ? e.from === node.id && e.to === parts.center.id : e.from === parts.center.id && e.to === node.id));
    if (!edge) return [];
    const score = pairWith({ center: parts.center.id, moves: parts.moves }, node.id)?.score ?? null;
    return [{ node, sells, edge, score, words: keywordsBetween(parts.keywords, parts.center.id, node.id), x: 0, y: 0, r: Math.round(radiusOf(score) * k), t: 0, above: false }];
  };
  const left = parts.suppliers.nodes.flatMap((n) => made(n, true));
  const right = parts.customers.nodes.flatMap((n) => made(n, false));
  const partners = [...left, ...right];
  const both = left.length > 0 && right.length > 0;

  const words: Word[] = parts.keywords
    .map((key) => ({ ...key, of: partners.filter((p) => p.words.includes(key.name)), x: 0, y: 0, t: 0, r: wordRadius(key.contracts.length) }))
    .filter((w) => w.of.length > 0)
    .slice(0, WORDS);

  const rank = (p: Partner) => {
    const i = words.findIndex((w) => p.words.includes(w.name));
    return i < 0 ? 99 : i;
  };
  const place = (list: Partner[], from: number, to: number) =>
    list.toSorted((a, b) => rank(a) - rank(b)).forEach((p, i, all) => {
      p.t = ((from + ((to - from) * (i + 0.5)) / all.length) * Math.PI) / 180;
      p.x = Math.round(center.x + Math.cos(p.t) * width * 0.285);
      p.y = Math.round(center.y + Math.sin(p.t) * height * 0.336);
      p.above = p.y < center.y - 60 * k;
    });
  if (both) {
    place(left, 115, 245);
    place(right, -72, 72);
  } else place(partners, -90, 270);

  for (const w of words) {
    const x = w.of.reduce((sum, p) => sum + Math.cos(p.t), 0);
    const y = w.of.reduce((sum, p) => sum + Math.sin(p.t), 0);
    const spans = w.of.some((p) => p.sells) && w.of.some((p) => !p.sells);
    const up = y < 0 || (y <= 0.5 && !words.some((o) => o !== w && o.t < -1.2));
    w.t = spans ? (up ? -Math.PI / 2 : Math.PI / 2) : Math.atan2(y, x);
    // 회사 하나의 키워드는 그 회사의 바로 바깥이 아니라 비스듬한 곳에 둔다. 바로 바깥에는 이름이 있다
    if (w.of.length === 1) w.t += words.indexOf(w) % 2 ? 0.32 : -0.32;
  }
  words.sort((a, b) => a.t - b.t);
  // 가까이 놓인 키워드를 조금씩 밀어 떼어 놓는다
  for (let n = 0; n < 200; n++) {
    words.forEach((w, i) => {
      const next = words[(i + 1) % words.length]!;
      if (next === w) return;
      const gap = (next.t - w.t + Math.PI * 4) % (Math.PI * 2);
      if (gap < 0.3 || gap > Math.PI * 2 - 0.02) {
        w.t -= 0.01;
        next.t += 0.01;
      }
    });
  }
  // 키워드의 원이 회사의 동그라미나 이름을 덮지 않는 곳이 나올 때까지 위아래로 조금씩 옮긴다.
  // 가운데에서의 거리를 번갈아 달리해 한 줄로 늘어서지 않게 한다
  const taken: Box[] = [ARROWS, boxOf(center), ...partners.flatMap((p) => [boxOf(p), nameBox(p)])];
  words.forEach((w, i) => {
    const far = i % 2 ? 0.9 : 1;
    w.x = Math.round(clamp(center.x + Math.cos(w.t) * width * 0.45 * far, w.r + 6, width - w.r - 6));
    const first = Math.round(clamp(center.y + Math.sin(w.t) * height * 0.46 * far, w.r + 6, height - w.r - 6));
    const pill = (y: number): Box => [w.x - w.r - 4, y - w.r - 4, w.x + w.r + 4, y + w.r + 4];
    const away = Math.sin(w.t) < 0 ? -1 : 1;
    const tries = Array.from({ length: 2 * SLIDES + 1 }, (_, n) => first + (n % 2 ? away : -away) * Math.ceil(n / 2) * SLIDE)
      .filter((y) => y >= w.r + 6 && y <= height - w.r - 6);
    w.y = tries.find((y) => !taken.some((box) => overlaps(box, pill(y)))) ?? first;
    taken.push(pill(w.y));
  });

  const arrows = partners.map((p) => {
    const [a, b] = p.sells ? [p, center] : [center, p];
    const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const [u, v] = [(b.x - a.x) / length, (b.y - a.y) / length];
    const [x, y] = [b.x - u * (b.r + 3), b.y - v * (b.r + 3)];
    const head = [[x, y], [x - u * 12 - v * 5, y - v * 12 + u * 5], [x - u * 12 + v * 5, y - v * 12 - u * 5]].map((point) => point.join(',')).join(' ');
    return { id: p.edge.id, partner: p, line: [a.x + u * a.r, a.y + v * a.r, x - u * 9, y - v * 9] as [number, number, number, number], head };
  });
  return { width, height, center, partners, words, arrows };
}
