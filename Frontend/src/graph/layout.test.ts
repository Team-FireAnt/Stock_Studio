import { describe, expect, it } from "vitest";
import type { GraphEdge, GraphNode, NodeType, Relations } from "@/lib/types";
import { COMPANY_LIMIT, edgeLine, fitName, pickCompanies, placeGraph, radiusOf, resized, splitLines, widthOf, type Placed, type Spot } from "./layout";
import { roleOf, type Neighbor } from "./model";

const CENTER: GraphNode = { id: "company:990010", type: "company", name: "미리내반도체" };
const node = (id: string, name = "이름여섯글자"): GraphNode => ({ id, type: id.split(":")[0] as NodeType, name });
const around = (id: string, kind: string, from: string, to: string): Neighbor => {
  const edge: GraphEdge = { from, to, kind, directed: kind === "supply" || kind === "next", label: null, strength: null, source: null, link: null, since: null };
  return { node: node(id), edges: [edge] };
};
const company = (index: number) => `company:9901${String(index).padStart(2, "0")}`;
const supplier = (index: number) => around(company(index), "supply", company(index), CENTER.id);
const customer = (index: number) => around(company(50 + index), "supply", CENTER.id, company(50 + index));
const moved = (index: number) => around(company(80 + index), "co_movement", CENTER.id, company(80 + index));
const many = <T>(count: number, make: (index: number) => T): T[] => Array.from({ length: count }, (_, index) => make(index));

interface Area { id: string; left: number; right: number; top: number; bottom: number }
const area = (id: string, x: number, y: number, halfWidth: number, halfHeight: number): Area => ({ id, left: x - halfWidth, right: x + halfWidth, top: y - halfHeight, bottom: y + halfHeight });
/** 상자가 차지하는 곳. 동그라미는 원과 그 이름이다. */
const areasOf = (spot: Spot): Area[] =>
  spot.r === undefined ? [area(spot.node.id, spot.x, spot.y, spot.w / 2, spot.h / 2)] : [area(spot.node.id, spot.x, spot.y, spot.r, spot.r), area(spot.node.id, spot.x, spot.labelY, (widthOf(spot.node.name ?? "") * 13) / 2, 7)];
const overlaps = ({ center, spots }: Placed): string[] => {
  const areas = [area("가운데", center.x, center.y, center.r ?? center.w / 2, center.r ?? center.h / 2), ...spots.flatMap(areasOf)];
  return areas.flatMap((a, index) => areas.slice(index + 1).filter((b) => a.id !== b.id && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom).map((b) => `${a.id} ${b.id}`));
};

describe("지식 그래프의 자리", () => {
  it("파는 쪽은 왼쪽, 사는 쪽은 오른쪽이고 방향이 없으면 빈 쪽에 놓는다", () => {
    const placed = placeGraph(CENTER, [supplier(1), supplier(2), customer(1), moved(1)], () => 0.5, undefined, 700, 480);
    const isLeft = (id: string) => placed.spots.find((spot) => spot.node.id === id)!.x < placed.center.x;
    expect([supplier(1), supplier(2), customer(1), moved(1)].map((item) => isLeft(item.node.id))).toEqual([true, true, false, false]);
  });
  it("서로 납품하는 곳은 빈 쪽에 놓고, 아홉 곳을 고를 때 빠뜨리지 않는다", () => {
    const both: Neighbor = { ...supplier(9), edges: [...supplier(9).edges, { ...supplier(9).edges[0], from: CENTER.id, to: company(9) }] };
    const placed = placeGraph(CENTER, [both, supplier(1), supplier(2)], () => 0.5, undefined, 700, 480);
    expect(placed.spots.find((spot) => spot.node.id === company(9))!.x).toBeGreaterThan(placed.center.x);
    expect(pickCompanies([...many(10, moved), both], CENTER.id).map((item) => item.node.id)).toContain(company(9));
  });
  it("아홉 곳만 고르고 한쪽이 통째로 빠지지 않는다", () => {
    const picked = pickCompanies([...many(12, supplier), ...many(2, customer), ...many(5, moved)], CENTER.id);
    expect(picked).toHaveLength(COMPANY_LIMIT);
    expect(picked.filter((item) => roleOf(item, CENTER.id) === "customer")).toHaveLength(2);
    expect(pickCompanies([...many(3, supplier), ...many(9, moved)], CENTER.id).filter((item) => roleOf(item, CENTER.id) === null)).toHaveLength(6);
  });
  it("무엇이 몇 개든 그림 안에 들어가고 서로 겹치지 않는다", () => {
    const problems: string[] = [];
    for (const [width, height] of [[460, 440], [560, 480], [700, 480], [820, 520], [1000, 560]]) {
      for (const sellers of [0, 1, 3, 5, 9]) for (const buyers of [0, 2, 4]) for (const events of [0, 1, 5, 10]) for (const themes of [0, 2, 5]) {
        const neighbors = [...many(sellers, supplier), ...many(buyers, customer), ...many(events, (index) => around(`${index % 2 ? "issue" : "event"}:${index}`, "subject", `event:${index}`, CENTER.id)), ...many(themes, (index) => around(`theme:T${index}`, "theme", CENTER.id, `theme:T${index}`))];
        const placed = placeGraph(CENTER, neighbors, (id) => (Number(id.slice(-1)) % 3) * 0.35, undefined, width, height);
        const about = `${width}×${height} 파는 곳 ${sellers} 사는 곳 ${buyers} 사건 ${events} 테마 ${themes}`;
        for (const { id, left, right, top, bottom } of placed.spots.flatMap(areasOf)) if (left < 0 || right > width || top < 0 || bottom > height) problems.push(`${about}: ${id}이 그림 밖`);
        problems.push(...overlaps(placed).map((pair) => `${about}: ${pair}`));
      }
    }
    expect(problems).toEqual([]);
  });
  it("이슈를 가운데 두면 사건을 받은 차례대로 늘어놓고, 다 못 그리면 옛것을 뺀다", () => {
    const issue = node("issue:9");
    const events = many(12, (index) => around(`event:${index + 10}`, "part_of", `event:${index + 10}`, issue.id));
    const few = placeGraph(issue, events.slice(0, 3), () => null, undefined, 700, 480).spots;
    expect([...few].sort((a, b) => a.x - b.x).map((spot) => spot.node.id)).toEqual(["event:10", "event:11", "event:12"]);
    expect(placeGraph(issue, events, () => null, undefined, 700, 480).spots.at(-1)?.node.id).toBe("event:21");
  });
  it("이슈와 사건이 한 줄에 다 들어가지 않으면 두 줄로 나눈다", () => {
    const both = [...many(5, (index) => around(`event:${index}`, "subject", `event:${index}`, CENTER.id)), ...many(5, (index) => around(`issue:${index}`, "issue", CENTER.id, `issue:${index}`))];
    const { spots } = placeGraph(CENTER, both, () => null, undefined, 700, 480);
    expect(spots).toHaveLength(10);
    expect([...new Set(spots.map((spot) => spot.y))]).toHaveLength(2);
  });
  it("원의 크기를 바꿔도 자리는 그대로다", () => {
    const [spot] = placeGraph(CENTER, [supplier(1)], () => 0.8, undefined, 700, 480).spots;
    const small = resized(spot, 0.1, 1);
    expect([small.x, small.y]).toEqual([spot.x, spot.y]);
    expect(small.r).toBeLessThan(spot.r!);
    expect(small.labelY - small.y - small.r!).toBeCloseTo(spot.labelY - spot.y - spot.r!);
  });
  it("사건을 가운데 두면 앞의 사건은 왼쪽, 뒤의 사건은 오른쪽, 속한 이슈는 위다", () => {
    const event = node("event:5");
    const { center, spots } = placeGraph(event, [around("event:4", "next", "event:4", event.id), around("event:6", "next", event.id, "event:6"), around("issue:1", "part_of", event.id, "issue:1")], () => null, undefined, 700, 480);
    const place = (id: string) => spots.find((spot) => spot.node.id === id)!;
    expect(place("event:4").x).toBeLessThan(center.x);
    expect(place("event:6").x).toBeGreaterThan(center.x);
    expect(place("issue:1").y).toBeLessThan(center.y);
  });
  it("공시의 말은 이어진 회사 쪽 바깥에 열네 개까지 놓는다", () => {
    const contract = (from: string, to: string) => ({ from, to, content: null, link: null, since: null });
    const relations: Relations = {
      center: "990010", contracts: null, co_movement: null,
      keywords: [...many(20, (index) => ({ name: `말${index}`, contracts: [contract(company(index % 3).slice(8), "990010")] })), { name: "딴 회사", contracts: [contract("990777", "990888")] }],
    };
    const { center, spots, keywords } = placeGraph(CENTER, many(3, supplier), () => 0.5, relations, 700, 480);
    expect(keywords).toHaveLength(14);
    for (const keyword of keywords) {
      expect(keyword.x).toBeLessThan(Math.min(center.x, ...spots.map((spot) => spot.x)));
      expect(keyword.y).toBeGreaterThan(0);
      expect(keyword.y).toBeLessThan(480);
    }
    const ys = keywords.map((keyword) => keyword.y).sort((a, b) => a - b);
    expect(Math.min(...ys.slice(1).map((y, index) => y - ys[index]))).toBeGreaterThan(20);
  });
});

describe("원과 선과 글자", () => {
  it("점수가 높을수록 원이 크다", () => {
    expect(radiusOf(0.7)).toBeGreaterThan(radiusOf(0.3));
    expect(radiusOf(-0.5)).toBe(radiusOf(0));
  });
  it("선은 원과 네모의 가장자리에서 멈춘다", () => {
    expect(edgeLine({ x: 0, y: 0, r: 10 }, { x: 100, y: 0, r: 20 }, {}, 5)).toEqual({ x1: 10, y1: 0, x2: 80, y2: 0 });
    expect(edgeLine({ x: 0, y: 0, r: 10 }, { x: 0, y: 100, w: 80, h: 40 }, {}, 5)).toEqual({ x1: 0, y1: 10, x2: 0, y2: 80 });
  });
  it("화살촉이 있는 쪽은 상자에 묻히지 않게 띄운다", () => {
    expect(edgeLine({ x: 0, y: 0, r: 10 }, { x: 100, y: 0, r: 20 }, { start: true, end: true }, 5)).toEqual({ x1: 15, y1: 0, x2: 75, y2: 0 });
  });
  it("이름은 줄을 나눠서라도 원 안에 다 들어간다", () => {
    for (const name of ["가나", "미리내반도체", "아주긴이름의항공우주시스템", "ABC Holdings", "한"]) {
      const { lines, size } = fitName(name, 40);
      expect(lines.join("").replace(/ /g, "")).toBe(name.replace(/ /g, ""));
      expect(size).toBeGreaterThan(8);
      expect(lines.length * size * 1.22).toBeLessThan(80);
      expect(Math.max(...lines.map(widthOf)) * size).toBeLessThan(80);
    }
  });
  it("네모 안의 이름은 되도록 띄어쓰기에서 나누고, 넘치면 끝을 줄인다", () => {
    expect(splitLines("레이더 정비 용역 공급계약", 9, 2)).toEqual(["레이더 정비 용역", "공급계약"]);
    expect(splitLines("짧은 이름", 9, 2)).toEqual(["짧은 이름"]);
    expect(splitLines("반도체 장비·소재", (widthOf("반도체 장비·소재") * 13 + 26 - 26) / 13, 1)).toEqual(["반도체 장비·소재"]); // 이름에 꼭 맞춘 너비
    const cut = splitLines("정부, 방위산업 수출 금융 지원 확대 방안 발표", 9, 2);
    expect(cut).toHaveLength(2);
    expect(cut[1].endsWith("…")).toBe(true);
    expect(Math.max(...cut.map(widthOf))).toBeLessThanOrEqual(9.6);
    expect(splitLines("띄어쓰기없이아주길게이어진사건의이름입니다", 9, 2)).toHaveLength(2);
  });
});
