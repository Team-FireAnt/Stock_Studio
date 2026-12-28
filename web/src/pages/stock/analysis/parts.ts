import type { Graph, GraphEdge, GraphNode } from '../../../api/types';

/** 같은 뜻으로 가운데 종목과 이어진 종목들 */
export interface Group {
  title: string;
  nodes: GraphNode[];
}

/** 그래프를 뜻이 같은 것끼리 나눈 것. 그림과 목록이 함께 쓴다 */
export interface Parts {
  center: GraphNode;
  /** 가운데 종목에 납품하는 회사. 없으면 nodes 가 비어 있다 */
  suppliers: Group;
  customers: Group;
  /** 납품 관계는 없고 테마만 같은 종목. 테마가 여럿이면 앞의 테마에 넣는다 */
  peers: Group[];
  themes: GraphNode[];
  markets: GraphNode[];
  /** 종목마다 이어진 오늘의 공시와 뉴스 */
  events: Map<string, GraphNode[]>;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export function partsOf({ center, nodes, edges }: Graph): Parts {
  const has = (from: string, to: string, kind: GraphEdge['kind']) =>
    edges.some((e) => e.kind === kind && e.from === from && e.to === to);
  const stocks = nodes.filter((n) => n.kind === 'stock' && n.id !== center);
  const themes = nodes.filter((n) => n.kind === 'theme');
  const suppliers = stocks.filter((n) => has(n.id, center, 'supplies'));
  const customers = stocks.filter((n) => has(center, n.id, 'supplies') && !suppliers.includes(n));
  const others = stocks.filter((n) => !suppliers.includes(n) && !customers.includes(n));
  const themeOf = (n: GraphNode) => themes.find((t) => has(n.id, t.id, 'theme'));

  const events = new Map<string, GraphNode[]>();
  for (const n of nodes) {
    const about = n.kind === 'event' && edges.find((e) => e.from === n.id)?.to;
    if (about) events.set(about, [...(events.get(about) ?? []), n]);
  }
  return {
    center: nodes.find((n) => n.id === center)!,
    suppliers: { title: '납품하는 회사', nodes: suppliers },
    customers: { title: '납품받는 회사', nodes: customers },
    peers: themes
      .map((t) => ({ title: `같은 테마 ${t.name}`, nodes: others.filter((n) => themeOf(n) === t) }))
      .filter((g) => g.nodes.length > 0),
    themes, events, nodes, edges,
    markets: nodes.filter((n) => n.kind === 'market'),
  };
}

/**
 * 그림에 그릴 것. 자리가 없어서 뺀 납품사(folded)는 덜어 낸다.
 * 그 가운데 하나를 골랐으면 그리고, 그 자리만큼 맨 뒤에 있던 납품사를 뺀다.
 */
export function drawable(graph: Graph, picked: string | undefined): Graph {
  const { center, nodes, edges, folded } = graph;
  const out = new Set(folded);
  if (picked && out.delete(picked)) {
    const partners = new Set(edges.flatMap((e) => (e.kind === 'supplies' && [e.from, e.to].includes(center) ? [e.from, e.to] : [])));
    const last = nodes.findLast((n) => partners.has(n.id) && !out.has(n.id) && n.id !== center && n.id !== picked);
    if (last) out.add(last.id);
  }
  const kept = edges.filter((e) => !out.has(e.from) && !out.has(e.to));
  // 공시와 뉴스는 이야기하는 종목의 상자에 딸려 있다. 그 종목이 빠지면 그릴 자리가 없으므로 함께 뺀다
  const lost = (n: GraphNode) => n.kind === 'event' && !kept.some((e) => e.from === n.id);
  return { ...graph, folded: [...out], nodes: nodes.filter((n) => !out.has(n.id) && !lost(n)), edges: kept };
}

/** 두 종목 사이의 관계 하나 */
export interface Tie {
  edge: GraphEdge;
  /** 둘 다 든 테마. 납품이면 없다 */
  theme?: GraphNode;
}

/** 가운데 종목과 다른 종목 사이의 관계. 납품이 먼저다 */
export function tiesWith({ center, themes, edges }: Parts, other: string): Tie[] {
  const between = (e: GraphEdge) =>
    (e.from === other && e.to === center.id) || (e.from === center.id && e.to === other);
  return [
    ...edges.filter((e) => e.kind === 'supplies' && between(e)).map((edge) => ({ edge })),
    ...themes.flatMap((theme) => {
      const edge = edges.find((e) => e.kind === 'theme' && e.from === other && e.to === theme.id);
      return edge ? [{ edge, theme }] : [];
    }),
  ];
}

/**
 * 과거 기록에서 [먼저 오른 종목, 뒤따랐는지 볼 종목].
 * 납품이면 사는 회사가 앞이고, 테마만 같으면 보고 있는 종목이 앞이다. swap 이면 거꾸로 본다.
 */
export function orderOf(
  { center }: Parts, other: GraphNode, ties: readonly Tie[], swap: boolean,
): [GraphNode, GraphNode] {
  const buyer = ties.find((t) => t.edge.kind === 'supplies')?.edge.to ?? center.id;
  return (buyer === center.id) !== swap ? [center, other] : [other, center];
}

/** 점이나 선 하나와 이어진 것의 id. 테마로 이어진 종목은 그 테마를 지나 가운데 종목까지 따라간다 */
export function near({ center, edges }: Parts, id: string): Set<string> {
  const touching = edges.filter((e) => e.id === id || e.from === id || e.to === id);
  const through = edges.filter((e) =>
    e.kind === 'theme' && e.from === center.id && touching.some((t) => t.kind === 'theme' && t.to === e.to));
  return new Set([id, ...[...touching, ...through].flatMap((e) => [e.id, e.from, e.to])]);
}

/**
 * 선을 누르면 보여 줄 점. 어느 선이든 한쪽 끝을 고른 것과 같다.
 * 가운데 종목에서 나간 선이면 반대쪽 끝이고, 다른 종목의 선이면 그 종목이다.
 */
export function nodeOf(edge: GraphEdge, center: string): string {
  if (edge.kind === 'event') return edge.from;
  return edge.from === center ? edge.to : edge.from;
}

/** 처음에 골라 둘 것. 납품 관계가 있으면 그 가운데 가장 먼저 온 종목이다(확인했고 많이 움직인 순서) */
export function firstPick({ suppliers, customers, peers, themes, markets }: Parts): GraphNode | undefined {
  const stocks = [...customers.nodes, ...suppliers.nodes, ...peers.flatMap((g) => g.nodes)];
  return stocks.find((n) => n.change_pct !== null) ?? stocks[0] ?? themes[0] ?? markets[0];
}
