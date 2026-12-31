import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { classes, Problem, Segmented, useSize } from "@/components/ui";
import { number } from "@/lib/format";
import { useStore } from "@/lib/store";
import type { Graph, NodeType, Relations } from "@/lib/types";
import { switches, type Path } from "./data";
import { CenterDetail, LinkDetail } from "./GraphDetail";
import { GraphList } from "./GraphList";
import { placeGraph, resized, scaleOf, type Placed } from "./layout";
import { edgeKey, isCounted, kindsOf, movementScore, neighborsOf, supplyPartners, switchOf, type Kind, type Neighbor } from "./model";
import { Picture, type Marks } from "./Picture";
import "./graph.css";

const LIST_UNDER = 440; // 이보다 좁으면 그림 대신 목록(FE-GRAPH-09)
const LEAST_SIZE = 80;

/** 분석 탭과 디버거가 함께 쓰는 그림과 설명(관계 명세 10.1, 10.5). 무엇을 읽고 어느 순간을 보일지는 부르는 쪽이 정한다. */
export function GraphView({ path, graph, error, onRetry, relations, past = false, waiting = false, caption, controls, notice, onMore, slots, marks, only, compact = false }: {
  path: Path; graph: Graph | undefined; error: unknown; onRetry: () => void; relations: Relations | undefined;
  /** 지난 순간의 그림인지. 지금의 등락률을 붙이지 않는다. */
  past?: boolean;
  /** 그림은 있고 설명은 아직 읽지 못했다. */
  waiting?: boolean;
  /** 언제까지 알려진 것인지. */
  caption: string; controls?: ReactNode; notice?: ReactNode; onMore: (kind: string) => void;
  /** 지난 순간의 그림에서 자리를 미리 정해 둘 것들. 앞으로 나올 것의 자리까지 비워 두어 막대를 옮겨도 상자가 움직이지 않는다. */
  slots?: (isOn: (kind: string) => boolean) => Neighbor[]; marks?: Marks;
  /** 종류를 고르지 않고 준 것만 그린다. 오른쪽에는 이것을 적는다. */
  only?: ReactNode; compact?: boolean;
}) {
  const [box, size] = useSize<HTMLDivElement>();
  const [view, setView] = useState<"picture" | "list" | null>(null);
  const [chosen, setChosen] = useState<{ id: string | null } | null>(null);
  useEffect(() => setChosen(null), [path.center]);
  const chosenKinds = useStore(switches);
  const isFixed = only !== undefined;

  const kinds = useMemo(() => {
    if (!graph) return [];
    const all = kindsOf(graph, chosenKinds);
    return isFixed ? all.map((kind) => ({ ...kind, on: true })) : all;
  }, [graph, chosenKinds, isFixed]);
  const onKey = kinds.filter((kind) => kind.on).map((kind) => kind.kind).join();
  const isOn = useMemo(() => {
    const on = new Set(onKey.split(","));
    return (kind: string) => on.has(kind);
  }, [onKey]);
  const neighbors = useMemo(() => (graph ? neighborsOf(graph, isOn) : []), [graph, isOn]);
  const places = useMemo(() => slots?.(isOn), [slots, isOn]);
  const { width, height } = size;
  const placed = useMemo(() => (graph && width >= LEAST_SIZE && height >= LEAST_SIZE ? placeAll(graph, neighbors, places, relations, width, height) : null), [graph, neighbors, places, relations, width, height]);

  const shown = view ?? (width > 0 && width < LIST_UNDER ? "list" : "picture");
  // 회사를 열면 가장 강한 납품 관계부터 보여 준다. 나머지는 가운데 것의 설명부터 보여 준다.
  const first = graph?.center.type === "company" && !isFixed ? supplyPartners(graph).find((node) => neighbors.some((item) => item.node.id === node.id))?.id ?? null : null;
  const linked = chosen ? chosen.id : first;
  const picked = linked !== null && neighbors.some((item) => item.node.id === linked) ? linked : null;
  const choose = isFixed ? path.go : (id: string) => setChosen({ id });
  const flip = ({ kind, on }: Kind) => graph && switches.set((now) => ({ ...now, [switchOf(kind, graph.center.type)]: !on }));
  const partial = kinds.filter((kind) => kind.on && kind.count !== null && countOf(graph, kind.kind) < kind.count);
  const hidden = placed ? neighbors.length - placed.spots.length : 0;

  return (
    <div className={classes("graph-area", compact && "compact")}>
      <section className="card graph-card">
        <div className="graph-head">
          <h2>지식 그래프</h2>
          <span className="muted">{caption}</span>
          <span className="grow" />
          {controls}
          <Segmented label="보는 모양" value={shown} onChange={setView} options={[{ value: "picture", label: "그림" }, { value: "list", label: "목록" }]} />
        </div>
        <div className="graph-steps">
          <button type="button" className="icon-button" aria-label="앞의 그림으로" title="앞의 그림으로" disabled={!path.hasBefore} onClick={() => path.step(-1)}><Icon name="left" size={18} /></button>
          <button type="button" className="icon-button" aria-label="뒤의 그림으로" title="뒤의 그림으로" disabled={!path.hasAfter} onClick={() => path.step(1)}><Icon name="right" size={18} /></button>
          {!isFixed && kinds.length > 0 && (
            <div className="graph-kinds" role="group" aria-label="보여 줄 관계의 종류">
              {kinds.map((kind) => <button key={kind.kind} type="button" className="chip small" aria-pressed={kind.on} onClick={() => flip(kind)}>{kind.name} <span>{kind.count === null ? "모름" : number(kind.count)}</span></button>)}
            </div>
          )}
        </div>
        {notice}
        <div ref={box} className="graph-body">
          {!graph ? (error ? <Problem error={error} onRetry={onRetry} title="관계를 읽지 못했어요" /> : <div className="graph-wait"><span className="spinner" /></div>)
            : graph.edges === null ? <Unknown center={graph.center.type} />
              : shown === "list" ? <GraphList graph={graph} kinds={kinds} relations={relations} chosen={picked} marks={marks} onChoose={choose} onCenter={path.go} onMore={onMore} />
                : neighbors.length === 0 ? <Nothing kinds={kinds} isFixed={isFixed} />
                  : placed && (
                    <Picture
                      graph={graph} placed={placed} width={width} height={height} chosen={picked} onChoose={choose} onCenter={path.go} marks={marks} isOn={isOn}
                      hasScore={(id) => graph.center.type !== "company" || movementScore(graph.edges, relations, graph.center.id, id) !== null}
                    />
                  )}
        </div>
        {shown === "picture" && neighbors.length > 0 && (
          <div className="graph-legend">
            {(hidden > 0 || (!isFixed && partial.length > 0)) && (
              <p>
                {hidden > 0 && <span>자리가 모자라 {number(neighbors.length)}개 가운데 {number(neighbors.length - hidden)}개만 그렸어요. <button type="button" className="link" onClick={() => setView("list")}>모두 보기</button></span>}
                {!isFixed && partial.map((kind) => <span key={kind.kind}>{leftText(kind, countOf(graph, kind.kind))} <button type="button" className="link" onClick={() => onMore(kind.kind)}>더 보기</button></span>)}
              </p>
            )}
            <Legend center={graph!.center.type} neighbors={neighbors} marks={marks} hasWords={Boolean(placed?.keywords.length)} />
          </div>
        )}
      </section>
      <section className="card graph-detail" aria-label="고른 것의 설명" aria-live="polite">
        {!graph || graph.edges === null ? null
          : picked ? <LinkDetail graph={graph} id={picked} relations={relations} past={past} waiting={waiting} marks={marks} onBack={() => setChosen({ id: null })} />
            : only ?? <CenterDetail graph={graph} past={past} waiting={waiting} onCenter={path.go} />}
      </section>
    </div>
  );
}

const LARGEST = 0.8; // 가장 큰 원이 되는 점수

/** 지금 그릴 것의 자리. 미리 정해 둔 자리가 있으면 가장 큰 원을 놓을 만큼 띄워 두고, 원의 크기만 그 순간의 점수로 바꾼다. */
function placeAll(graph: Graph, neighbors: Neighbor[], places: Neighbor[] | undefined, relations: Relations | undefined, width: number, height: number): Placed {
  const { center } = graph;
  // 회사가 아닌 것을 가운데 두면 함께 움직인 점수가 없다. 선의 세기로 원의 크기를 정한다.
  const strengths = new Map(neighbors.map(({ node, edges }) => [node.id, edges.reduce<number | null>((most, { strength }) => (strength === null ? most : Math.max(most ?? 0, strength)), null)]));
  const score = (id: string) => (center.type === "company" ? movementScore(graph.edges, relations, center.id, id) : strengths.get(id) ?? null);
  if (!places) return placeGraph(center, neighbors, score, relations, width, height);
  const placed = placeGraph(center, places, () => LARGEST, relations, width, height);
  const now = new Map(neighbors.map((neighbor) => [neighbor.node.id, neighbor]));
  const spots = placed.spots.flatMap((spot) => {
    const neighbor = now.get(spot.node.id);
    return neighbor ? [resized({ ...spot, neighbor, node: neighbor.node }, score(spot.node.id), scaleOf(width, height))] : [];
  });
  return { ...placed, spots };
}

/** 아직 받지 않은 것의 수. 사건과 이슈는 최근 것부터 온다(관계 명세 10.2). */
const leftText = ({ kind, name, count }: Kind, shown: number): string =>
  kind === "issue" || kind === "subject" ? `예전 ${name} ${number(count! - shown)}개` : `${name} ${number(count)}개 가운데 ${number(shown)}개`;

const countOf = (graph: Graph | undefined, kind: string): number => (graph?.edges ?? []).filter((edge) => edge.kind === kind).length;

function Unknown({ center }: { center: NodeType }) {
  return (
    <div className="empty">
      <strong>{center === "event" ? "이때는 아직 알려지지 않은 사건이에요" : center === "issue" ? "이때는 아직 알려지지 않은 이슈예요" : "이때의 관계를 알 수 없어요"}</strong>
      <span>{center === "event" || center === "issue" ? "더 뒤의 때로 옮기거나 앞의 그림으로 돌아가 주세요." : "자료를 모으기 전이거나, 우리 목록에 없는 회사예요."}</span>
    </div>
  );
}

function Nothing({ kinds, isFixed }: { kinds: Kind[]; isFixed: boolean }) {
  if (isFixed) return <div className="empty"><strong>이날 이때까지 알려진 사건이 없어요</strong></div>;
  const hidden = kinds.some((kind) => !kind.on && kind.count);
  const unknown = kinds.filter((kind) => kind.on && kind.count === null).map((kind) => kind.name);
  return (
    <div className="empty">
      <strong>{hidden ? "켜 둔 종류에는 이어진 것이 없어요" : "이어진 것이 없어요"}</strong>
      <span>{hidden ? "위에서 다른 종류를 켜면 볼 수 있어요." : "받아 둔 공시와 기사에서 찾지 못했어요."}{unknown.length > 0 && ` 아직 모르는 것: ${unknown.join(", ")}`}</span>
    </div>
  );
}

/** 지금 그림에 있는 것만 설명한다. */
function Legend({ center, neighbors, marks, hasWords }: { center: NodeType; neighbors: Neighbor[]; marks?: Marks; hasWords: boolean }) {
  const edges = neighbors.flatMap((item) => item.edges);
  const has = (kind: string) => edges.some((edge) => edge.kind === kind);
  const marked = (set: ReadonlySet<string> | undefined) => set !== undefined && set.size > 0 && edges.some((edge) => set.has(edgeKey(edge)));
  const notes = [
    marked(marks?.reason) && "가장 굵은 선: 전략의 조건에 쓴 관계",
    marked(marks?.fresh) && "＋: 새로 생긴 관계",
    marked(marks?.gone) && "흐린 점선: 끝난 관계",
    has("supply") && "주황 화살표: 납품하는 방향",
    has("ownership") && "회색 화살표: 지분을 가진 쪽에서 그 회사로",
    edges.some((edge) => edge.strength !== null) && "굵은 선일수록 강한 관계",
    edges.some((edge) => isCounted(edge.kind)) && "점선: 주가나 기사로 계산한 관계",
    center === "company" && neighbors.some((item) => item.node.type === "company") && "동그라미가 클수록 하루 등락률이 가운데 회사와 비슷했음, 점선 동그라미는 모름",
    hasWords && "작은 점: 공시에 적힌 말. 마우스를 올리면 보여요",
  ].filter((note) => note !== false);
  return <p>{notes.map((note) => <span key={note}>{note}</span>)}</p>;
}
