import { describe, expect, it } from "vitest";
import { isoOf, secondsOf } from "@/lib/clock";
import type { Graph, GraphChanges, GraphEdge, NodeType, PastEdge, Relations } from "@/lib/types";
import {
  codeOf, edgeKey, edgesAround, eventsAround, eventsBetween, everShown, graphOf, issuesIn, kindsOf, mergeGraphs, movementScore, nameIn, neighborsOf, pictureAt, readLog, roleOf, storyDay, supplyPartners, switchOf,
} from "./model";

const CENTER = "company:990010";
const node = (id: string, name = `이름 ${id}`) => ({ id, type: id.split(":")[0] as NodeType, name });
const edge = (kind: string, from: string, to: string, strength: number | null = null): GraphEdge => ({
  from, to, kind, strength, directed: kind === "supply" || kind === "next", label: null, source: "공시", link: null, since: "2026-01-02",
});
const graph = (edges: GraphEdge[], counts: Graph["counts"] = {}): Graph => ({
  at: "2026-12-30T10:00:00+09:00", center: { ...node(CENTER, "미리내반도체"), type: "company", detail: null }, edges, counts,
  nodes: [...new Set(edges.flatMap((item) => [item.from, item.to]))].filter((id) => id !== CENTER).map((id) => node(id)),
});
const all = () => true;

describe("지식 그래프의 종류", () => {
  const counts = { subject: 2, supply: 12, ownership: null, theme: 1, co_movement: 4, issue: 0, new_kind: 3 };
  it("처음에는 이슈, 공급, 지분, 테마만 켜고, 꺼 둔 것도 개수를 보여 준다", () => {
    const kinds = kindsOf(graph([], counts), {});
    expect(kinds.filter((kind) => kind.on).map((kind) => kind.name)).toEqual(["이슈", "공급", "지분", "테마"]);
    expect(kinds.find((kind) => kind.kind === "co_movement")).toMatchObject({ name: "같이 움직임", count: 4, on: false });
  });
  it("없음은 0이고 모름은 null이다", () => {
    const kinds = kindsOf(graph([], counts), {});
    expect(kinds.find((kind) => kind.kind === "issue")?.count).toBe(0);
    expect(kinds.find((kind) => kind.kind === "ownership")?.count).toBeNull();
  });
  it("모르는 종류가 와도 빠뜨리지 않는다", () => {
    expect(kindsOf(graph([], counts), {}).at(-1)).toEqual({ kind: "new_kind", name: "new_kind", count: 3, on: false });
  });
  it("고른 것은 다른 회사로 넘어가도 그대로고, 사건의 것과 섞이지 않는다", () => {
    const switches = { [switchOf("supply", "company")]: false, [switchOf("subject", "company")]: true };
    expect(kindsOf(graph([], counts), switches).filter((kind) => kind.on).map((kind) => kind.kind)).toEqual(["issue", "subject", "ownership", "theme"]);
    const event: Graph = { ...graph([], { subject: 1, next: 0, related: 6 }), center: { ...node("event:7"), type: "event", detail: null } };
    expect(kindsOf(event, switches)).toEqual([
      { kind: "subject", name: "주인공", count: 1, on: true }, { kind: "next", name: "앞뒤 사건", count: 0, on: true }, { kind: "related", name: "연관 종목", count: 6, on: true },
    ]);
  });
});

describe("가운데와 이어진 것", () => {
  const made = graph([
    edge("supply", "company:990020", CENTER, 0.5), edge("supply", CENTER, "company:990030", 0.4), edge("supply", CENTER, "company:990020", 0.3),
    edge("co_movement", CENTER, "company:990030", 0.6), edge("theme", CENTER, "theme:T01", 0.2),
  ]);
  it("한 쌍의 선은 하나로 모으고, 끈 종류는 뺀다", () => {
    expect(neighborsOf(made, all).map((item) => [item.node.id, item.edges.length])).toEqual([["company:990020", 2], ["company:990030", 2], ["theme:T01", 1]]);
    expect(neighborsOf(made, (kind) => kind === "theme").map((item) => item.node.id)).toEqual(["theme:T01"]);
  });
  it("납품하는 곳과 받는 곳을 가른다", () => {
    const [both, customer, theme] = neighborsOf(made, all);
    expect([both, customer, theme].map((item) => roleOf(item, CENTER))).toEqual(["both", "customer", null]);
    expect(supplyPartners(made).map((item) => codeOf(item.id))).toEqual(["990020", "990030"]);
  });
  it("해외나 비상장 회사는 종목 코드가 없다", () => {
    expect([codeOf("company:990020"), codeOf("company:x12"), codeOf("event:990020")]).toEqual(["990020", null, null]);
    expect(nameIn({ ...made, nodes: [{ id: "company:x12", type: "company", name: null }] }, "company:x12")).toBe("이름 모름");
  });
  it("이슈의 사건끼리 이은 선은 따로 준다", () => {
    const issue: Graph = { ...graph([edge("part_of", "event:1", "issue:9"), edge("part_of", "event:2", "issue:9"), edge("next", "event:1", "event:2")]), center: { ...node("issue:9"), type: "issue", detail: null } };
    expect(neighborsOf(issue, all)).toHaveLength(2);
    expect(edgesAround(issue, all).map((item) => item.kind)).toEqual(["next"]);
  });
  it("이슈의 사건은 이슈에 넣은 날이 아니라 일어난 차례로 늘어놓는다", () => {
    const joined = (id: string): GraphEdge => ({ ...edge("part_of", id, "issue:9"), since: "2026-05-22" });
    const next = (from: string, to: string, since: string): GraphEdge => ({ ...edge("next", from, to), since });
    const center: Graph["center"] = { ...node("issue:9"), type: "issue", detail: { started_on: "2026-02-27", last_news_at: null, articles_by_day: null } };
    const issue: Graph = { ...graph([joined("event:7"), joined("event:5"), joined("event:9"), next("event:5", "event:7", "2026-05-22"), next("event:7", "event:9", "2026-11-30")], { part_of: 3 }), center };
    expect(neighborsOf(issue, (kind) => kind === "part_of").map((item) => [item.node.id, storyDay(issue, item.node.id)])).toEqual([["event:5", "2026-02-27"], ["event:7", "2026-05-22"], ["event:9", "2026-11-30"]]);
    expect(storyDay({ ...issue, counts: { part_of: 8 } }, "event:5")).toBeNull(); // 앞에 더 있으면 시작한 날의 사건이 아니다
  });
  it("앞 사건이 알려진 날은 이 답으로 알 수 없다", () => {
    const event: Graph = { ...graph([edge("next", "event:1", "event:2"), edge("next", "event:2", "event:3")]), center: { ...node("event:2"), type: "event", detail: null } };
    expect([storyDay(event, "event:1"), storyDay(event, "event:3")]).toEqual([null, "2026-01-02"]);
  });
  it("더 읽은 종류만 바꿔 끼운다", () => {
    const more = graph([edge("supply", "company:990020", CENTER, 0.5), edge("supply", "company:990040", CENTER, 0.1)]);
    const merged = mergeGraphs(made, [more]);
    expect(merged.edges?.filter((item) => item.kind === "supply")).toHaveLength(2);
    expect(merged.edges?.filter((item) => item.kind !== "supply")).toHaveLength(2);
    expect(merged.nodes?.map((item) => item.id)).toContain("company:990040");
  });
  it("함께 움직인 점수는 모르면 null이다", () => {
    const relations: Relations = { center: "990010", contracts: null, keywords: null, co_movement: { started_on: null, window_days: 120, threshold: 0.3, pairs: [{ from: "990020", to: "990010", score: 0.1, hit_days: [], miss_days: [] }] } };
    expect(movementScore(made.edges, relations, CENTER, "company:990020")).toBe(0.1); // 낮아서 선이 되지 않은 짝
    expect(movementScore(made.edges, undefined, CENTER, "company:990030")).toBe(0.6);
    expect(movementScore(made.edges, undefined, CENTER, "company:990020")).toBeNull();
  });
});

describe("지난 순간의 그림", () => {
  const at = (text: string) => secondsOf(`2026-05-${text}:00+09:00`);
  const supply = (other: string, strength: number): PastEdge => ({ from: other, to: CENTER, kind: "supply", strength });
  const answer: GraphChanges = {
    start: { nodes: [node("company:990020"), node("company:990030"), node("event:5")], edges: [supply("company:990020", 0.6), supply("company:990030", 0.2), { from: "event:5", to: CENTER, kind: "subject", strength: null }] },
    changes: [
      { no: 1, at: "2026-05-02T09:12:00+09:00", do: "add", node: node("company:990040") },
      { no: 1, at: "2026-05-02T09:12:00+09:00", do: "add", edge: supply("company:990040", 0.4) },
      { no: 2, at: "2026-05-10T09:00:00+09:00", do: "remove", edge: supply("company:990020", 0.6) },
      { no: 2, at: "2026-05-10T09:00:00+09:00", do: "remove", node: node("company:990020") },
      { no: 3, at: "2026-05-20T10:00:00+09:00", do: "update", edge: supply("company:990030", 0.9) },
      { no: 4, at: "2026-05-21T10:00:00+09:00", do: "add", edge: supply("company:990020", 0.5) },
    ],
  };
  const log = readLog(CENTER, answer);
  const drawn = (t: number) => (graphOf(log, pictureAt(log, t), isoOf(t), undefined).edges ?? []).map((item) => `${item.kind} ${item.from}`);

  it("그 순간까지만 적용하고 뒤의 일은 보이지 않는다", () => {
    expect(drawn(at("02T09:11"))).toEqual(["supply company:990020", "supply company:990030", "subject event:5"]);
    expect(drawn(at("02T09:12"))).toContain("supply company:990040");
  });
  it("새로 생긴 것과 사라진 것을 가른다", () => {
    const picture = pictureAt(log, at("10T09:00"));
    expect([...picture.gone.values()].map((item) => item.value.from)).toEqual(["company:990020"]);
    expect([...picture.edges.values()].filter((item) => item.since > 0).map((item) => item.value.from)).toEqual(["company:990040"]);
    expect(picture.nodes.get("company:990020")?.name).toBe("이름 company:990020"); // 사라진 것도 이름을 안다
  });
  it("사라졌다가 돌아온 것은 새로 생긴 것이 아니다", () => {
    const picture = pictureAt(log, at("21T10:00"));
    expect(picture.gone.size).toBe(0);
    expect(picture.edges.get(`supply|company:990020|${CENTER}`)).toEqual({ value: supply("company:990020", 0.5), since: 0 });
  });
  it("종류마다 강한 것부터 그 순간의 순위로 자른다", () => {
    const many = readLog(CENTER, { start: { nodes: [], edges: Array.from({ length: 7 }, (_, index) => supply(`company:99010${index}`, 0.7 - index / 10)) }, changes: [{ no: 1, at: "2026-05-02T09:00:00+09:00", do: "update", edge: supply("company:990106", 0.99) }] });
    const top = (t: number) => graphOf(many, pictureAt(many, t), "", undefined);
    expect(top(0).edges?.map((item) => item.from.at(-1))).toEqual(["0", "1", "2", "3", "4"]);
    expect(top(at("02T09:00")).edges?.map((item) => item.from.at(-1))).toEqual(["6", "0", "1", "2", "3"]);
    expect(top(0).counts).toEqual({ supply: 7 }); // 자르기 전의 개수다
    expect(everShown(many, 0, all).map((item) => item.node.id.at(-1))).toEqual(["0", "1", "2", "3", "4", "6"]);
  });
  it("전략의 조건에 쓴 선은 순위가 낮아도 그리고, 자리도 먼저 잡는다", () => {
    const many = readLog(CENTER, { start: { nodes: [], edges: Array.from({ length: 9 }, (_, index) => supply(`company:99010${index}`, 0.9 - index / 10)) }, changes: [] });
    const take = { most: () => 5, keep: new Set([edgeKey(supply("company:990108", 0))]) };
    expect(graphOf(many, pictureAt(many, 0), "", undefined, take).edges?.map((item) => item.from.at(-1))).toEqual(["0", "1", "2", "3", "4", "8"]);
    expect(everShown(many, 0, all, take)[0].node.id).toBe("company:990108");
  });
  it("끝난 관계는 그림에만 두고 개수에는 넣지 않는다", () => {
    const t = at("10T09:00");
    const picture = pictureAt(log, t);
    const made = graphOf(log, picture, isoOf(t), undefined, undefined, [...picture.gone.values()].map((item) => item.value));
    expect(made.edges?.map((item) => item.from)).toContain("company:990020");
    expect(made.nodes?.map((item) => item.name)).toContain("이름 company:990020");
    expect(made.counts?.supply).toBe(2);
  });
  it("막대가 움직이는 동안에는 받아 둔 목록에서 세고, 모르는 종류는 모름으로 둔다", () => {
    const answer: Graph = { ...graph([], { supply: 40, theme: 2, ownership: null }), at: isoOf(at("02T09:11")) };
    expect(graphOf(log, pictureAt(log, at("02T09:11")), isoOf(at("02T09:11")), answer).counts).toEqual({ supply: 40, theme: 2, ownership: null });
    expect(graphOf(log, pictureAt(log, at("02T09:12")), isoOf(at("02T09:12")), answer).counts).toEqual({ supply: 3, subject: 1, theme: 0, ownership: null });
  });
  it("선의 방향은 종류로 안다", () => {
    expect(graphOf(log, pictureAt(log, 0), "", undefined).edges?.map((item) => item.directed)).toEqual([true, true, false]);
  });
  it("모르는 회사와 자료가 없던 때는 빈 목록이 아니라 null이다", () => {
    const unknown = readLog(CENTER, { start: { nodes: null, edges: null }, changes: null });
    expect(graphOf(unknown, pictureAt(unknown, 1), "", undefined)).toMatchObject({ nodes: null, edges: null, counts: null });
  });

  it("그날 알려진 사건만 모은다. 이슈에 들면서 다시 적힌 옛 사건은 넣지 않는다", () => {
    const issue = readLog("issue:9", {
      start: { nodes: [], edges: [] }, changes: [
        { no: 5, at: "2026-05-20T10:00:00+09:00", do: "add", node: node("event:5") }, { no: 5, at: "2026-05-20T10:00:00+09:00", do: "add", node: { ...node("event:6"), stage: "검토" } },
        { no: 6, at: "2026-05-20T11:00:00+09:00", do: "update", node: { ...node("event:6"), stage: "확정" } }, { no: 7, at: "2026-05-21T11:00:00+09:00", do: "add", node: node("event:7") },
      ],
    });
    expect(eventsBetween([log, issue], at("20T00:00"), at("20T10:30")).map((event) => [event.node.id, event.node.stage, event.isNew])).toEqual([["event:6", "검토", true]]);
    expect(eventsBetween([log, issue], at("20T00:00"), at("20T15:00")).map((event) => event.node.stage)).toEqual(["확정"]);
    expect(eventsBetween([log, issue], at("19T00:00"), at("19T15:00"))).toEqual([]);
  });
  it("그날의 사건만 둘레에 둔다", () => {
    const made = eventsAround({ ...node(CENTER) }, [{ node: { ...node("event:6"), stage: "확정" }, t: at("20T10:00"), isNew: false }], "");
    expect(neighborsOf(made, all).map((item) => item.node.id)).toEqual(["event:6"]);
    expect(made.edges?.[0]).toMatchObject({ label: "확정 · 내용이 달라짐", since: isoOf(at("20T10:00")) });
    expect(made.counts).toEqual({ subject: 1 });
  });
  it("회사의 목록에서 이슈를 찾는다", () => {
    const withIssue = readLog(CENTER, { start: { nodes: [node("issue:1")], edges: [] }, changes: [{ no: 1, at: "2026-05-02T09:00:00+09:00", do: "add", node: node("issue:2") }] });
    expect(issuesIn(withIssue)).toEqual(["issue:1", "issue:2"]);
  });
});
