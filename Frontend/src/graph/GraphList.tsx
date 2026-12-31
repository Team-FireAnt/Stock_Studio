import { Icon } from "@/components/Icon";
import { StockName } from "@/components/stock";
import { Avatar, classes } from "@/components/ui";
import { number } from "@/lib/format";
import type { Graph, GraphEdge, Relations } from "@/lib/types";
import { hitRate, strengthText } from "./GraphDetail";
import { isBox } from "./layout";
import { codeOf, edgeKey, kindName, nameIn, otherEnd, pairWith, storyDay, touches, typeOf, type Kind } from "./model";
import { dayText, type Marks } from "./Picture";

// 그림 대신 보는 목록(FE-GRAPH-09). 관계의 종류마다 나눠 적는다.

export function GraphList({ graph, kinds, relations, chosen, marks, onChoose, onCenter, onMore }: {
  graph: Graph; kinds: Kind[]; relations: Relations | undefined; chosen: string | null; marks?: Marks; onChoose: (id: string) => void; onCenter: (id: string) => void; onMore: (kind: string) => void;
}) {
  const { id } = graph.center;
  return (
    <div className="graph-list">
      {kinds.filter((kind) => kind.on && !(graph.center.type === "issue" && kind.kind === "next")).map((kind) => {
        const edges = (graph.edges ?? []).filter((edge) => edge.kind === kind.kind && touches(edge, id));
        return (
          <section key={kind.kind}>
            <h3>{kind.name} <small className="muted">{kind.count === null ? "모름" : kind.count === 0 ? "없음" : edges.length < kind.count ? `${number(kind.count)}개 가운데 ${number(edges.length)}개` : `${number(kind.count)}개`}</small></h3>
            <ul>
              {edges.map((edge) => <Row key={edgeKey(edge)} graph={graph} edge={edge} relations={relations} marks={marks} on={chosen === otherEnd(edge, id)} onChoose={onChoose} onCenter={onCenter} />)}
            </ul>
            {kind.count !== null && edges.length < kind.count && <button type="button" className="link" onClick={() => onMore(kind.kind)}>더 보기</button>}
          </section>
        );
      })}
    </div>
  );
}

/** 화살표가 있는 관계에서 상대의 구실. 앞은 상대에서 가운데로 오는 화살표고, 뒤는 가운데에서 상대로 가는 화살표다. */
const ROLES: Record<string, [from: string, to: string]> = { supply: ["납품하는 곳", "납품받는 곳"], ownership: ["지분을 가진 곳", "지분을 준 회사"], next: ["앞의 사건", "뒤의 사건"] };

function Row({ graph, edge, relations, marks, on, onChoose, onCenter }: {
  graph: Graph; edge: GraphEdge; relations: Relations | undefined; marks?: Marks; on: boolean; onChoose: (id: string) => void; onCenter: (id: string) => void;
}) {
  const { center } = graph;
  const id = otherEnd(edge, center.id);
  const name = nameIn(graph, id);
  const code = codeOf(id);
  const role = ROLES[edge.kind]?.[edge.to === center.id ? 0 : 1];
  const label = edge.kind !== "next" && edge.label !== name && edge.label !== kindName(edge.kind, center.type) ? edge.label : null; // 이름이나 묶음의 제목과 같은 말은 다시 적지 않는다
  const mark = marks?.gone.has(edgeKey(edge)) ? "끝난 관계" : marks?.fresh.has(edgeKey(edge)) ? "새로 생김" : null;
  const sub = [mark, marks?.reason.has(edgeKey(edge)) && "전략의 조건에 씀", role, label, strengthText(edge)].filter(Boolean).join(" · ") || edge.source;
  const { rate, hits, days } = hitRate(pairWith(relations, center.id, id));
  return (
    <li className={classes(on && "on")}>
      <button type="button" className="graph-list-row" aria-pressed={on} onClick={() => onChoose(id)}>
        {code ? <StockName code={code} name={name} sub={sub} /> : <span className="stock-name">{typeOf(id) === "company" && <Avatar code={id} name={name} />}<span className="names"><strong title={name}>{name}</strong><small>{[isBox(typeOf(id)) && dayText(storyDay(graph, id), graph.at), sub].filter(Boolean).join(" · ")}</small></span></span>}
        <span className="grow" />
        {code && relations && <span className="right"><b>{rate === null ? "–" : `${rate}%`}</b><small className="muted">{days > 0 ? `${days}일 중 ${hits}일` : "함께 움직인 기록 없음"}</small></span>}
      </button>
      <button type="button" className="icon-button" aria-label={`${name} 가운데로`} title="가운데로" onClick={() => onCenter(id)}><Icon name="graph" size={18} /></button>
    </li>
  );
}
