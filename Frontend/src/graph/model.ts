import { dayOf, isoOf, secondsOf } from "@/lib/clock";
import type { Graph, GraphChanges, GraphEdge, GraphNode, MovementPair, NodeType, PastEdge, PastNode, Relations } from "@/lib/types";

// 관계 명세 10절의 JSON을 화면이 쓰기 좋게 읽는다. 화면을 모르는 계산만 둔다.
// 관계의 종류는 늘거나 줄 수 있다(관계 명세 7.1). 모르는 종류가 와도 이름만 없을 뿐 그대로 그린다.

export const PER_KIND = 5; // 지난 순간의 그림에서 종류마다 그리는 수. 서버가 `/graph`에서 주는 수와 같다
export const MORE = 30; // 더 보기를 누를 때마다 더 읽는 수

export const companyId = (code: string): string => `company:${code}`;
/** 상장사의 종목 코드. 해외나 비상장 회사와, 회사가 아닌 것은 null이다. */
export const codeOf = (id: string): string | null => /^company:([0-9A-Z]{6})$/.exec(id)?.[1] ?? null;
export const typeOf = (id: string): NodeType => id.slice(0, id.indexOf(":")) as NodeType;
export const nameIn = (graph: Pick<Graph, "center" | "nodes">, id: string): string =>
  (graph.center.id === id ? graph.center.name : graph.nodes?.find((node) => node.id === id)?.name) ?? (typeOf(id) === "company" ? codeOf(id) : null) ?? "이름 모름";

// ------------------------------------------------------------------ 관계의 종류

const NAMES: Record<string, string> = {
  issue: "이슈", subject: "사건", supply: "공급", ownership: "지분", theme: "테마",
  co_movement: "같이 움직임", co_mention: "함께 언급", same_customer: "같은 고객사",
};
const EVENT_NAMES: Record<string, string> = { subject: "주인공", mentioned: "함께 나온 회사", next: "앞뒤 사건", related: "연관 종목", part_of: "속한 이슈" };
const ISSUE_NAMES: Record<string, string> = { part_of: "사건", next: "사건의 차례", issue: "주인공" };
const ON_AT_FIRST = new Set(["issue", "supply", "ownership", "theme"]); // 관계 명세 10.1
const COUNTED = new Set(["co_movement", "co_mention", "same_customer", "related"]);

/** 공시나 기사에 적힌 것이 아니라 셈해서 얻은 관계인지. */
export const isCounted = (kind: string): boolean => COUNTED.has(kind);

export function kindName(kind: string, center: NodeType): string {
  if (center === "theme" && kind === "theme") return "속한 회사";
  return (center === "event" ? EVENT_NAMES : center === "issue" ? ISSUE_NAMES : NAMES)[kind] ?? NAMES[kind] ?? EVENT_NAMES[kind] ?? kind;
}

export interface Kind { kind: string; name: string; count: number | null; on: boolean }
/** 켜고 끈 것. 사건과 이슈는 회사와 이어진 것이 달라서 따로 기억한다. */
export type Switches = Readonly<Record<string, boolean>>;
export const switchOf = (kind: string, center: NodeType): string => (center === "event" || center === "issue" ? `story:${kind}` : kind);

/** 켜고 끌 수 있는 종류와 전체 개수. 사건과 이슈를 가운데 두면 처음에 모두 켜 둔다. 끄면 그림이 비기 때문이다. */
export function kindsOf(graph: Graph, switches: Switches): Kind[] {
  const { type } = graph.center;
  const order = Object.keys(NAMES);
  const place = (kind: string) => (order.includes(kind) ? order.indexOf(kind) : order.length);
  return Object.entries(graph.counts ?? {}).sort(([a], [b]) => (type === "company" || type === "theme" ? place(a) - place(b) : 0)).map(([kind, count]) => ({
    kind, count, name: kindName(kind, type), on: switches[switchOf(kind, type)] ?? (type === "event" || type === "issue" || ON_AT_FIRST.has(kind)),
  }));
}

// ------------------------------------------------------------------ 이어진 것

/** 가운데와 바로 이어진 것 하나. 한 쌍의 선을 모두 모은다. */
export interface Neighbor { node: GraphNode; edges: GraphEdge[] }

export const touches = (edge: { from: string; to: string }, id: string): boolean => edge.from === id || edge.to === id;
export const otherEnd = (edge: { from: string; to: string }, id: string): string => (edge.from === id ? edge.to : edge.from);

export function neighborsOf(graph: Graph, isOn: (kind: string) => boolean): Neighbor[] {
  const { id } = graph.center;
  const nodes = new Map((graph.nodes ?? []).map((node) => [node.id, node]));
  const found = new Map<string, Neighbor>();
  for (const edge of graph.edges ?? []) {
    if (!isOn(edge.kind) || !touches(edge, id)) continue;
    const other = otherEnd(edge, id);
    const known = found.get(other);
    if (known) known.edges.push(edge);
    else found.set(other, { node: nodes.get(other) ?? { id: other, type: typeOf(other), name: null }, edges: [edge] });
  }
  const all = [...found.values()];
  return graph.center.type === "issue" ? [...inOrder(graph, all.filter((item) => item.node.type === "event")), ...all.filter((item) => item.node.type !== "event")] : all;
}

/** 이슈의 사건을 일어난 차례로 늘어놓는다. 이슈에 넣은 날은 사건이 알려진 날과 다를 수 있어서 차례를 이은 선을 따른다. */
function inOrder(graph: Graph, events: Neighbor[]): Neighbor[] {
  const before = new Map((graph.edges ?? []).filter((edge) => edge.kind === "next").map((edge) => [edge.to, edge.from]));
  const rest = [...events].reverse(); // 서버는 최근 것부터 준다
  const ordered: Neighbor[] = [];
  while (rest.length > 0) {
    const first = rest.findIndex((item) => !rest.some((other) => other.node.id === before.get(item.node.id)));
    ordered.push(...rest.splice(Math.max(0, first), 1));
  }
  return ordered;
}

/** 둘레의 사건이 알려진 날과 이슈가 시작한 날. 이 답만으로 알 수 없으면 null이다. 사건끼리 이은 선의 날짜는 뒤 사건의 것이다. */
export function storyDay({ center, edges, counts }: Graph, id: string): string | null {
  const all = edges ?? [];
  if (center.type === "company" || center.type === "theme") return all.find((edge) => (edge.kind === "subject" || edge.kind === "issue") && touches(edge, id))?.since ?? null;
  const before = all.find((edge) => edge.kind === "next" && edge.to === id);
  if (before) return before.since;
  const isWhole = counts?.part_of === all.filter((edge) => edge.kind === "part_of").length;
  return center.type === "issue" && isWhole ? center.detail?.started_on ?? null : null;
}

/** 둘레에 있는 것끼리의 선. 이슈의 사건들이 차례로 이어진다. */
export const edgesAround = (graph: Graph, isOn: (kind: string) => boolean): GraphEdge[] => (graph.edges ?? []).filter((edge) => isOn(edge.kind) && !touches(edge, graph.center.id));

export type Role = "supplier" | "customer" | "both";
/** 가운데 회사에 납품하는 곳인지, 가운데 회사가 납품하는 곳인지. 납품 관계가 없으면 null이다. */
export function roleOf(neighbor: Neighbor, center: string): Role | null {
  const supply = neighbor.edges.filter((edge) => edge.kind === "supply");
  if (supply.length === 0) return null;
  const sells = supply.some((edge) => edge.to === center);
  const buys = supply.some((edge) => edge.from === center);
  return sells && buys ? "both" : sells ? "supplier" : "customer";
}

/** 납품 관계가 있는 회사. 강한 것부터. */
export const supplyPartners = (graph: Graph): GraphNode[] => neighborsOf(graph, (kind) => kind === "supply").map((neighbor) => neighbor.node);

/** 한 종류를 더 읽은 답을 앞의 답에 합친다. */
export function mergeGraphs(base: Graph, more: readonly Graph[]): Graph {
  const kinds = new Set(more.flatMap((graph) => (graph.edges ?? []).map((edge) => edge.kind)));
  if (kinds.size === 0 || !base.edges || !base.nodes) return base;
  const nodes = new Map([...base.nodes, ...more.flatMap((graph) => graph.nodes ?? [])].map((node) => [node.id, node]));
  return { ...base, nodes: [...nodes.values()], edges: [...base.edges.filter((edge) => !kinds.has(edge.kind)), ...more.flatMap((graph) => graph.edges ?? [])] };
}

// ------------------------------------------------------------------ 함께 움직인 기록

export function pairWith(relations: Relations | undefined, center: string, other: string): MovementPair | null {
  const [a, b] = [codeOf(center), codeOf(other)];
  if (!a || !b) return null;
  return relations?.co_movement?.pairs.find((pair) => (pair.from === a && pair.to === b) || (pair.from === b && pair.to === a)) ?? null;
}

/** 함께 움직인 점수(FE-GRAPH-02). 점수가 낮은 짝은 선이 되지 않아서 계약 자료의 점수를 먼저 본다. 모르면 null이다. */
export function movementScore(edges: readonly PastEdge[] | null, relations: Relations | undefined, center: string, other: string): number | null {
  const edge = edges?.find((item) => item.kind === "co_movement" && touches(item, center) && touches(item, other));
  return pairWith(relations, center, other)?.score ?? edge?.strength ?? null;
}

// ------------------------------------------------------------------ 지난 순간(관계 명세 10.3, 10.5)

interface Step { t: number; do: "add" | "update" | "remove"; edge?: PastEdge; node?: PastNode }
/** 거래를 열 때 받아 둔 목록. 자료가 시작되기 전이거나 모르는 회사면 `nodes`와 `edges`가 null이다. */
export interface PastLog { center: string; nodes: PastNode[] | null; edges: PastEdge[] | null; steps: Step[] }
export interface Living<T> { value: T; since: number }
export interface PastPicture {
  nodes: Map<string, PastNode>;
  /** `since`는 목록 안에서 생긴 때다. 처음부터 있었으면 0이다. */
  edges: Map<string, Living<PastEdge>>;
  gone: Map<string, Living<PastEdge>>;
}

export const edgeKey = (edge: Pick<PastEdge, "from" | "to" | "kind">): string => `${edge.kind}|${edge.from}|${edge.to}`;

export function readLog(center: string, answer: GraphChanges): PastLog {
  return { center, nodes: answer.start.nodes, edges: answer.start.edges, steps: (answer.changes ?? []).map(({ at, ...step }) => ({ ...step, t: secondsOf(at) })) };
}

/** 받아 둔 목록에서 `t`까지만 적용한다. 뒤에 일어날 일은 들어가지 않는다. */
export function pictureAt(log: PastLog, t: number): PastPicture {
  const nodes = new Map((log.nodes ?? []).map((node) => [node.id, node]));
  const edges = new Map((log.edges ?? []).map((edge) => [edgeKey(edge), { value: edge, since: 0 }]));
  const gone = new Map<string, Living<PastEdge>>();
  const born = new Map([...edges.keys()].map((key) => [key, 0])); // 사라졌다가 돌아온 것은 새로 생긴 것이 아니다
  for (const step of log.steps) {
    if (step.t > t) break;
    // 사라진 것의 이름도 남겨 둔다. 사라졌다고 보여 줄 때 쓴다.
    if (step.node && step.do !== "remove") nodes.set(step.node.id, step.node);
    if (!step.edge) continue;
    const key = edgeKey(step.edge);
    if (step.do === "remove") {
      const before = edges.get(key);
      edges.delete(key);
      if (before) gone.set(key, { value: before.value, since: step.t });
    } else {
      if (!born.has(key)) born.set(key, step.t);
      edges.set(key, { value: step.edge, since: born.get(key)! });
      gone.delete(key);
    }
  }
  return { nodes, edges, gone };
}

/** 종류마다 몇 개까지 그릴지. `keep`에 든 선은 순위가 낮아도 남긴다. */
export interface Take { most: (kind: string) => number; keep: ReadonlySet<string> }
const TOP: Take = { most: () => PER_KIND, keep: new Set() };

/** 종류마다 강한 것부터 고른다. 세기가 없는 사건과 이슈는 나중에 알려진 것부터다. */
export function strongest(edges: Iterable<Living<PastEdge>>, { most, keep }: Take = TOP): Living<PastEdge>[] {
  const kinds = new Map<string, Living<PastEdge>[]>();
  for (const edge of edges) kinds.set(edge.value.kind, [...(kinds.get(edge.value.kind) ?? []), edge]);
  return [...kinds].flatMap(([kind, list]) => {
    const sorted = list.sort((a, b) => (b.value.strength ?? -1) - (a.value.strength ?? -1) || b.since - a.since);
    return sorted.filter((edge, index) => index < most(kind) || keep.has(edgeKey(edge.value)));
  });
}

const DIRECTED = new Set(["supply", "ownership", "next"]);
const asEdge = (edge: PastEdge, since = 0): GraphEdge => ({ ...edge, directed: DIRECTED.has(edge.kind), label: null, source: null, link: null, since: since > 0 ? dayOf(since) : null });
const asNode = ({ id, type, name }: PastNode): GraphNode => ({ id, type, name });

/**
 * 막대가 멈춘 순간의 그림. 멈췄을 때 물은 답이 있으면 선의 설명을 거기서 가져온다.
 * `ghosts`는 그 순간에 이미 끝난 선이다. 개수에는 넣지 않고 그림에만 둔다.
 */
export function graphOf(log: PastLog, picture: PastPicture, at: string, answer: Graph | undefined, take: Take = TOP, ghosts: readonly PastEdge[] = []): Graph {
  const told = new Map((answer?.edges ?? []).map((edge) => [edgeKey(edge), edge]));
  const edges = [...strongest(picture.edges.values(), take).map(({ value, since }) => told.get(edgeKey(value)) ?? asEdge(value, since)), ...ghosts.map((edge) => asEdge(edge))];
  const ids = new Set(edges.flatMap((edge) => [edge.from, edge.to]));
  const counts: Record<string, number> = {};
  for (const { value } of picture.edges.values()) counts[value.kind] = (counts[value.kind] ?? 0) + 1;
  return {
    at, center: answer?.center ?? { id: log.center, type: "company", name: null, detail: null },
    nodes: log.nodes && [...picture.nodes.values()].filter((node) => ids.has(node.id) && node.id !== log.center).map(asNode),
    edges: log.edges && edges, counts: log.edges && countsNow(counts, answer, answer?.at === at),
  };
}

/** 멈춘 순간의 답이 있으면 그 개수다. 막대가 움직이는 동안에는 받아 둔 목록에서 센다. */
function countsNow(counted: Record<string, number>, answer: Graph | undefined, isExact: boolean): Graph["counts"] {
  if (!answer?.counts) return counted;
  if (isExact) return answer.counts;
  const zeros = Object.fromEntries(Object.entries(answer.counts).map(([kind, count]) => [kind, count === null ? null : 0]));
  return { ...zeros, ...counted };
}

/** 목록에 적힌 때 가운데 한 번이라도 그려지는 것. 자리를 미리 정해 두면 막대를 옮겨도 상자가 움직이지 않는다. `keep`에 든 것과 `first`에 있던 것이 앞이다. */
export function everShown(log: PastLog, first: number, isOn: (kind: string) => boolean, take: Take = TOP): Neighbor[] {
  const found = new Map<string, Neighbor>();
  for (const t of [first, 0, ...log.steps.map((step) => step.t)]) {
    const picture = pictureAt(log, t);
    for (const { value } of strongest(picture.edges.values(), take)) {
      if (!isOn(value.kind) || !touches(value, log.center)) continue;
      const other = otherEnd(value, log.center);
      const known = found.get(other);
      if (!known) found.set(other, { node: asNode(picture.nodes.get(other) ?? { id: other, type: typeOf(other), name: null }), edges: [asEdge(value)] });
      else if (!known.edges.some((edge) => edgeKey(edge) === edgeKey(value))) known.edges.push(asEdge(value));
    }
  }
  const isKept = ({ edges }: Neighbor) => edges.some((edge) => take.keep.has(edgeKey(edge)));
  const all = [...found.values()];
  return [...all.filter(isKept), ...all.filter((item) => !isKept(item))];
}

export interface DayEvent { node: PastNode; t: number; isNew: boolean }
/** `from`부터 `t`까지 새로 알려졌거나 단계가 바뀐 사건. 회사의 목록에는 이슈에 든 사건이 없어서 이슈의 목록도 함께 본다. */
export function eventsBetween(logs: readonly PastLog[], from: number, t: number): DayEvent[] {
  const born = new Map(logs.flatMap((log) => (log.nodes ?? []).map((node) => [node.id, 0])));
  const steps = logs.flatMap((log) => log.steps).filter((step) => step.t <= t && step.do !== "remove" && step.node?.type === "event").sort((a, b) => a.t - b.t);
  const found = new Map<string, DayEvent>();
  for (const { node, t: at, do: what } of steps) {
    if (!node) continue;
    const known = born.has(node.id);
    if (!known) born.set(node.id, at);
    if (at < from || (known && what === "add")) continue; // 이슈에 들면서 다시 적힌 사건은 새 소식이 아니다
    found.set(node.id, { node, t: at, isNew: born.get(node.id)! >= from });
  }
  return [...found.values()];
}

/** 그날의 사건만 둘레에 둔 그림. 지식 그래프를 조건으로 쓰지 않는 전략에서 쓴다(관계 명세 10.5). */
export function eventsAround(center: GraphNode, events: readonly DayEvent[], at: string): Graph {
  const edges = events.map(({ node, t, isNew }): GraphEdge => ({
    from: node.id, to: center.id, kind: "subject", directed: false, label: [node.stage, !isNew && "내용이 달라짐"].filter(Boolean).join(" · ") || null, strength: null, source: null, link: null, since: isoOf(t),
  }));
  return { at, center: { ...center, type: "company", detail: null }, nodes: events.map(({ node }) => asNode(node)), edges, counts: { subject: events.length } };
}

/** 목록에 한 번이라도 나온 이슈. */
export const issuesIn = (log: PastLog): string[] =>
  [...new Set([...(log.nodes ?? []), ...log.steps.flatMap((step) => step.node ?? [])].filter((node) => node.type === "issue").map((node) => node.id))];
