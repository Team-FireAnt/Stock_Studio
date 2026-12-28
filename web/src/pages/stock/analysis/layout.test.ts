import { describe, expect, it } from 'vitest';
import type { Graph, GraphEdge, GraphNode } from '../../../api/types';
import { layout, linesOf, MIN_WIDTH, nameSize, type Box, type Layout, type WidthOf } from './layout';
import { drawable, partsOf } from './parts';

interface Shape {
  suppliers?: number;
  customers?: number;
  /** 테마마다 테마만 같은 종목의 수 */
  themes?: number[];
  /** 종목마다 공시와 뉴스의 수. 0 번이 가운데 종목이다 */
  events?: number[];
}

/** 모양만 정해서 만든 그래프. 납품하는 회사는 모두 첫 테마에도 들어 있어 선이 두 가지씩 나간다 */
function graphOf({ suppliers = 0, customers = 0, themes = [], events = [] }: Shape): Graph {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  const node = (id: string, kind: GraphNode['kind']) => {
    nodes.push({ id, kind, name: id, symbol: kind === 'stock' ? id : null, change_pct: 1, t: null, link: '' });
    return id;
  };
  const edge = (kind: GraphEdge['kind'], from: string, to: string, label = kind as string) =>
    edges.push({ id: `${from}>${to}:${label}`, from, to, kind, label, source: '', link: '', checked: '', since: '', verified: true });
  const many = (count: number, name: string) => Array.from({ length: count }, (_, i) => `${name}${i}`);

  const stocks = [node('center', 'stock')];
  for (const id of many(suppliers, 's')) stocks.push(node(id, 'stock')), edge('supplies', id, 'center');
  for (const id of many(customers, 'c')) stocks.push(node(id, 'stock')), edge('supplies', 'center', id);
  themes.forEach((peers, i) => {
    edge('theme', 'center', node(`t${i}`, 'theme'));
    for (const id of many(peers, `p${i}-`)) stocks.push(node(id, 'stock')), edge('theme', id, `t${i}`);
  });
  if (themes.length) for (const id of many(suppliers, 's')) edge('theme', id, 't0');
  edge('market', 'center', node('market', 'market'));
  events.forEach((count, i) => many(count, `e${i}-`).forEach((id) => edge('event', node(id, 'event'), stocks[i]!)));
  return { center: 'center', at: 0, nodes, edges, folded: [], note: '' };
}

/** 한글은 글자 크기만큼, 나머지는 그 0.6 배로 어림한다 */
const widthOf: WidthOf = (text, px) => [...text].reduce((sum, c) => sum + (/[가-힣]/.test(c) ? px : px * 0.6), 0);
const place = (shape: Shape, width = 656, height = 560) => layout(partsOf(graphOf(shape)), width, height, widthOf);
const apart = (a: Box, b: Box) => a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;

/** 선이 지나는 점들. M C H V Q 만 쓴다 */
function pointsOn(path: string): [number, number][] {
  const out: [number, number][] = [];
  let at: [number, number] = [0, 0];
  const go = (steps: number, f: (t: number) => [number, number]) => {
    for (let i = 0; i <= steps; i++) out.push(f(i / steps));
    at = out.at(-1)!;
  };
  for (const [, op, rest] of path.matchAll(/([MCHVQ])([^MCHVQ]*)/g)) {
    const v = rest!.trim().split(/[ ,]+/).map(Number);
    const [x, y] = at;
    const mix = (t: number, ...p: number[]) => {
      let row = p;
      while (row.length > 1) row = row.slice(1).map((b, i) => row[i]! * (1 - t) + b * t);
      return row[0]!;
    };
    if (op === 'M') at = [v[0]!, v[1]!];
    if (op === 'H') go(20, (t) => [mix(t, x, v[0]!), y]);
    if (op === 'V') go(20, (t) => [x, mix(t, y, v[0]!)]);
    if (op === 'Q') go(8, (t) => [mix(t, x, v[0]!, v[2]!), mix(t, y, v[1]!, v[3]!)]);
    if (op === 'C') go(60, (t) => [mix(t, x, v[0]!, v[2]!, v[4]!), mix(t, y, v[1]!, v[3]!, v[5]!)]);
  }
  return out;
}

/** 겹치거나 밖으로 나간 것, 다른 상자를 지나는 선 */
function problems({ width, height, boxes, headings, lines }: Layout): string[] {
  const all = [...boxes, ...headings.map((h) => [`제목 ${h.text}`, h] as const)];
  const inside = (b: Box, [x, y]: [number, number]) => x > b.x + 0.5 && x < b.x + b.w - 0.5 && y > b.y + 0.5 && y < b.y + b.h - 0.5;
  return [
    ...all.filter(([, b]) => b.x < 0 || b.y < 0 || b.x + b.w > width || b.y + b.h > height).map(([id]) => `${id} 가 밖에 있다`),
    ...all.flatMap(([a, x], i) => all.slice(i + 1).filter(([, y]) => !apart(x, y)).map(([b]) => `${a} 와 ${b} 가 겹친다`)),
    ...lines.flatMap(({ edge, path }) =>
      [...boxes].filter(([id, b]) => id !== edge.from && id !== edge.to && pointsOn(path).some((p) => inside(b, p)))
        .map(([id]) => `${edge.id} 가 ${id} 를 지난다`)),
  ];
}

describe('어떤 그래프도 겹치지 않는다', () => {
  const shapes: Record<string, Shape> = {
    '시장만 있는 종목': {},
    '납품하는 회사만 하나': { suppliers: 1 },
    '납품받는 회사만 하나': { customers: 1 },
    '테마만 있는 종목': { themes: [4] },
    '서버가 그리는 가장 큰 그림': { suppliers: 9, themes: [4, 0, 0], events: [2, 2, 1, 1] },
    '납품하는 회사가 모두 테마에 든 그림': { suppliers: 13, themes: [0], events: [0, 6] },
    '양쪽이 다 있는 그림': { suppliers: 5, customers: 4, themes: [2, 1, 1], events: [6] },
    '테마 셋에 소식 여섯': { themes: [4, 4, 4], events: [3, 0, 0, 0, 0, 3] },
  };
  for (const [name, shape] of Object.entries(shapes))
    for (const [width, height] of [[MIN_WIDTH, 300], [536, 440], [656, 560], [1100, 800]] as const)
      it(`${name}, ${width}×${height}`, () => {
        const found = place(shape, width, height);
        expect(problems(found)).toEqual([]);
        expect(found.boxes.size).toBe(graphOf(shape).nodes.length);
        expect(found.lines).toHaveLength(graphOf(shape).edges.length);
      });
});

it('그림에서 빼 둔 납품사를 골라도, 그릴 점에는 모두 자리가 있다', () => {
  const graph = { ...graphOf({ suppliers: 4, events: [1, 1, 1, 1] }), folded: ['s3'] };
  for (const picked of [undefined, 's3']) {
    const parts = partsOf(drawable(graph, picked));
    expect(parts.nodes.filter((n) => !layout(parts, 656, 560, widthOf).boxes.has(n.id))).toEqual([]);
  }
});

it('자리가 모자라면 겹치는 대신 그림이 길어진다', () => {
  const shape = { suppliers: 13, themes: [0] };
  expect(place(shape, 656, 300).height).toBeGreaterThan(560);
  const roomy = place(shape, 656, 900);
  expect(roomy.height * roomy.zoom).toBeCloseTo(900, -1);
});

describe('자리가 남으면 키운다', () => {
  it('화면에서 이름은 14px 에서 16px 사이다', () => {
    const { zoom } = place({ suppliers: 3 }, 1100, 800);
    expect(zoom).toBe(1.25);
    expect(nameSize(zoom) * zoom).toBe(16);
    expect(nameSize(1)).toBe(14);
  });
  it('어떤 크기에서도 줄어들거나 자리를 넘지 않고, 커지기 때문에 스크롤이 생기지 않는다', () => {
    for (let height = 300; height <= 900; height += 50) {
      const found = place({ suppliers: 9, themes: [4] }, 700, height);
      expect(found.zoom).toBeGreaterThanOrEqual(1);
      expect(found.width * found.zoom).toBeLessThanOrEqual(700);
      if (found.zoom > 1) expect(found.height * found.zoom).toBeLessThanOrEqual(height);
    }
  });
});

it('높이에 제한이 없으면 너비만 보고 키운다', () => {
  const found = place({ suppliers: 9, themes: [4] }, 800, 0);
  expect(found.zoom).toBeGreaterThan(1);
  expect(problems(found)).toEqual([]);
});

describe('이름은 자르지 않는다', () => {
  const named = (name: string, kind = 's0', width = MIN_WIDTH) => {
    const graph = graphOf({ suppliers: 2, customers: 1, themes: [0], events: [1] });
    graph.nodes.find((n) => n.id === kind)!.name = name;
    return layout(partsOf(graph), width, 560, widthOf);
  };
  it('등락률과 나란히 적을 자리가 없으면 등락률을 내려서 한 줄로 적는다', () => {
    const found = named('가나다라마바');
    expect([named('가나').low, found.low, found.boxes.get('s0')!.h]).toEqual([false, true, 40]);
  });
  it('그래도 긴 회사 이름만큼은 상자가 높아지고, 다른 상자와 겹치지 않는다', () => {
    const found = named('가나다라마바사아자차카타');
    expect(found.boxes.get('s0')!.h).toBeGreaterThan(found.boxes.get('s1')!.h);
    expect(problems(found)).toEqual([]);
  });
  it('보고 있는 종목도 그렇다', () => {
    const found = named('가나다라마바사아자차카타', 'center');
    expect(found.boxes.get('center')!.h).toBe(68 + 24);
    expect(problems(found)).toEqual([]);
  });
  it('뉴스 제목은 아무리 길어도 두 줄이다', () => {
    expect(named('가'.repeat(80), 'e0-0').boxes.get('e0-0')!.h).toBe(40 + 18);
  });
});

it('한글은 글자마다, 나머지는 낱말마다 줄을 나눈다', () => {
  const lines = (text: string, room: number) => linesOf(text, room, (t) => widthOf(t, 10, 600));
  expect(lines('가나다라', 41)).toBe(1);
  expect(lines('가나다라마', 41)).toBe(2);
  expect(lines('LS ELECTRIC', 60)).toBe(2);
  expect(lines('ELECTRIC', 20)).toBe(1);
});

it('보고 있는 종목은 가운데 높이에 있고, 옆줄이 하나뿐이면 전체가 가운데로 온다', () => {
  const both = place({ suppliers: 3, customers: 3 });
  const middle = both.boxes.get('center')!;
  expect(middle.y + middle.h / 2).toBeCloseTo(both.height / 2, 0);
  expect(middle.x + middle.w / 2).toBeCloseTo(both.width / 2, 0);

  const one = place({ customers: 3 });
  const [left, right] = [one.boxes.get('center')!, one.boxes.get('c0')!];
  expect(left.x).toBeCloseTo(one.width - (right.x + right.w), 0);
});

it('납품은 파는 회사에서 사는 회사로 화살표가 간다', () => {
  const { boxes, lines } = place({ suppliers: 1, customers: 1 });
  const tipOf = (id: string) => Number(/^M([\d.]+)/.exec(lines.find((l) => l.edge.id === id)!.head!)![1]);
  expect(tipOf('s0>center:supplies')).toBeCloseTo(boxes.get('center')!.x, 0);
  expect(tipOf('center>c0:supplies')).toBeCloseTo(boxes.get('c0')!.x, 0);
});

it('두 회사가 여러 가지를 납품하면 선을 나눠 그린다', () => {
  const graph = graphOf({ suppliers: 1 });
  const [first] = graph.edges;
  graph.edges.push({ ...first!, id: 's0>center:다른 부품', label: '다른 부품' });
  const paths = layout(partsOf(graph), 656, 560, widthOf).lines.filter((l) => l.edge.kind === 'supplies').map((l) => l.path);
  expect(new Set(paths).size).toBe(2);
});
