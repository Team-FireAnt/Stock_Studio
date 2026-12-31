import { useId, useState, type KeyboardEvent } from "react";
import { classes } from "@/components/ui";
import { secondsOf, shortDay, timeLabel } from "@/lib/clock";
import { josa } from "@/lib/hangul";
import type { Graph } from "@/lib/types";
import { edgeLine, fitName, splitLines, type Line, type Placed, type PlacedKeyword, type Shape, type Spot } from "./layout";
import { edgeKey, edgesAround, isCounted, nameIn, storyDay, type Neighbor } from "./model";

/** 지난 순간의 그림에만 있는 표시. 모두 선의 이름(`edgeKey`)이다. */
export interface Marks { fresh: ReadonlySet<string>; gone: ReadonlySet<string>; reason: ReadonlySet<string> }
const NO_MARKS: Marks = { fresh: new Set(), gone: new Set(), reason: new Set() };

type Arrow = "" | "-on" | "-plain";
const ARROWS: readonly Arrow[] = ["", "-on", "-plain"];
const ARROW = { size: 11, gap: 7 };
const BIG_ARROW = { size: 19, gap: 12 }; // 가장 굵은 선에 붙는 화살촉

const press = (run: () => void) => (event: KeyboardEvent) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  run();
};

/** `placed`에 있는 것만 그린다. 자리를 정하는 일은 부르는 쪽이 한다. `hasScore`는 함께 움직인 점수를 아는지다. */
export function Picture({ graph, placed, width, height, chosen, onChoose, onCenter, marks = NO_MARKS, isOn, hasScore }: {
  graph: Graph; placed: Placed; width: number; height: number; chosen: string | null; onChoose: (id: string) => void; onCenter: (id: string) => void; marks?: Marks;
  isOn: (kind: string) => boolean; hasScore: (id: string) => boolean;
}) {
  const id = useId();
  const [keyword, setKeyword] = useState<PlacedKeyword | null>(null);
  const { center, spots } = placed;
  const places = new Map<string, Shape>(spots.map((spot) => [spot.node.id, spot]));
  const name = nameIn(graph, graph.center.id);
  const arrowId = (kind: Arrow, size: number) => `${id}${kind}-${size}`;
  const arrow = (kind: Arrow, size = ARROW.size) => `url(#${arrowId(kind, size)})`;
  return (
    <svg className="graph-picture" width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="group" aria-label={`${josa(name, "과", "와")} 이어진 것`}>
      <defs>
        {ARROWS.map((kind) => [ARROW, BIG_ARROW].map(({ size }) => (
          <marker key={`${kind}${size}`} id={arrowId(kind, size)} viewBox="0 0 10 10" refX="4" refY="5" markerWidth={size} markerHeight={size} markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0 0.8 10 5 0 9.2Z" className={`graph-arrow${kind}`} /></marker>
        )))}
      </defs>
      {placed.keywords.map((item) => item.partners.map((partner) => {
        const spot = places.get(partner);
        return spot && <line key={`${item.name}:${partner}`} x1={item.x} y1={item.y} x2={spot.x} y2={spot.y} className={classes("graph-thread", keyword?.name === item.name && "on")} />;
      }))}
      {edgesAround(graph, isOn).map((edge) => {
        const [from, to] = [places.get(edge.from), places.get(edge.to)];
        return from && to && <line key={edgeKey(edge)} {...edgeLine(from, to, { end: edge.directed }, ARROW.gap)} className="graph-order" markerEnd={edge.directed ? arrow("-plain") : undefined} />;
      })}
      {spots.map((spot) => <Link key={spot.node.id} spot={spot} center={center} graph={graph} on={chosen === spot.node.id} marks={marks} arrow={arrow} onChoose={onChoose} />)}
      <CenterShape shape={center} name={name} />
      {spots.map((spot) => <Item key={spot.node.id} spot={spot} name={nameIn(graph, spot.node.id)} day={dayText(storyDay(graph, spot.node.id), graph.at)} marks={marks} hasScore={hasScore(spot.node.id)} onCenter={onCenter} />)}
      {placed.keywords.filter((item) => item.partners.some((partner) => places.has(partner))).map((item) => (
        <g key={item.name} className="graph-keyword" tabIndex={0} role="img" aria-label={item.name} onPointerEnter={() => setKeyword(item)} onPointerLeave={() => setKeyword(null)} onFocus={() => setKeyword(item)} onBlur={() => setKeyword(null)}>
          <circle cx={item.x} cy={item.y} r={item.r + 6} fill="transparent" />
          <circle cx={item.x} cy={item.y} r={item.r} className="dot" />
        </g>
      ))}
      {keyword && <KeywordName item={keyword} width={width} />}
    </svg>
  );
}

const isGone = (neighbor: Neighbor, marks: Marks) => neighbor.edges.every((edge) => marks.gone.has(edgeKey(edge)));
const isFresh = (neighbor: Neighbor, marks: Marks) => neighbor.edges.filter((edge) => !marks.gone.has(edgeKey(edge))).every((edge) => marks.fresh.has(edgeKey(edge)));

const LEAST_WIDTH = 1.4;
const WIDTH_RANGE = 4;
/** 세기를 선의 굵기로(관계 명세 7절). 세기가 없는 선은 보통 굵기다. */
const widthFor = (strengths: (number | null)[]): number => {
  const known = strengths.filter((strength) => strength !== null);
  return known.length === 0 ? 2 : LEAST_WIDTH + WIDTH_RANGE * Math.sqrt(Math.max(0, Math.min(1, Math.max(...known))));
};

/** 가운데와 이은 선. 한 쌍에 관계가 여럿이어도 선은 하나고, 누르면 모두 나온다(FE-GRAPH-06). */
function Link({ spot, center, graph, on, marks, arrow, onChoose }: {
  spot: Spot; center: Shape; graph: Graph; on: boolean; marks: Marks; arrow: (kind: Arrow, size?: number) => string; onChoose: (id: string) => void;
}) {
  const { node, neighbor } = spot;
  const centerId = graph.center.id;
  const gone = isGone(neighbor, marks);
  const edges = gone ? neighbor.edges : neighbor.edges.filter((edge) => !marks.gone.has(edgeKey(edge)));
  const coming = edges.some((edge) => edge.directed && edge.to === centerId);
  const going = edges.some((edge) => edge.directed && edge.from === centerId);
  const supply = edges.some((edge) => edge.kind === "supply");
  const reason = edges.some((edge) => marks.reason.has(edgeKey(edge)));
  const { size, gap } = reason ? BIG_ARROW : ARROW;
  const line: Line = edgeLine(center, spot, { start: coming, end: going }, gap);
  const run = () => onChoose(node.id);
  const head = arrow(on ? "-on" : supply && !gone ? "" : "-plain", size);
  return (
    <g
      className={classes("graph-edge", supply && "supply", edges.every((edge) => isCounted(edge.kind)) && "counted", on && "on", gone && "gone", reason && "reason")}
      role="button" tabIndex={0} aria-pressed={on} aria-label={`${josa(nameIn(graph, node.id), "과", "와")} 이은 선`} onClick={run} onKeyDown={press(run)}
    >
      <line {...line} className="hit" />
      <line {...line} className="line" style={{ strokeWidth: reason ? 7 : widthFor(edges.map((edge) => edge.strength)) }} markerStart={coming ? head : undefined} markerEnd={going ? head : undefined} />
    </g>
  );
}

function CenterShape({ shape, name }: { shape: Shape; name: string }) {
  const { x, y } = shape;
  const { lines, size } = shape.r !== undefined ? fitName(name, shape.r) : { lines: splitLines(name, (shape.w - 24) / 14, 3), size: 14 };
  return (
    <>
      {shape.r !== undefined ? <circle cx={x} cy={y} r={shape.r} className="graph-center" /> : <rect x={x - shape.w / 2} y={y - shape.h / 2} width={shape.w} height={shape.h} rx={14} className="graph-center" />}
      <text className="graph-center-name" style={{ fontSize: size }}>
        {lines.map((line, index) => <tspan key={index} x={x} y={y + (index - (lines.length - 1) / 2) * size * 1.22}>{line}</tspan>)}
      </text>
    </>
  );
}

/** 둘레의 하나. 누르면 가운데로 온다(관계 명세 10.1). */
function Item({ spot, name, day, marks, hasScore, onCenter }: { spot: Spot; name: string; day: string | null; marks: Marks; hasScore: boolean; onCenter: (id: string) => void }) {
  const { node, x, y, neighbor } = spot;
  const gone = isGone(neighbor, marks);
  const fresh = !gone && isFresh(neighbor, marks);
  const run = () => onCenter(node.id);
  const corner = spot.r !== undefined ? { x: x + spot.r * 0.72, y: y - spot.r * 0.72 } : { x: x + spot.w / 2 - 3, y: y - spot.h / 2 + 3 };
  return (
    <g className={classes("graph-node", node.type, gone && "gone")} role="button" tabIndex={0} aria-label={`${josa(name, "을", "를")} 가운데로`} onClick={run} onKeyDown={press(run)}>
      <title>{gone ? `${name} (끝난 관계)` : fresh ? `${name} (새로 생긴 관계)` : name}</title>
      {spot.r !== undefined ? (
        <>
          <circle cx={x} cy={y} r={Math.max(spot.r, 14)} fill="transparent" />
          <circle cx={x} cy={y} r={spot.r} className={classes("graph-circle", !hasScore && "unknown")} />
          <text x={x} y={spot.labelY} className="graph-name">{name}</text>
        </>
      ) : (
        <>
          <rect x={x - spot.w / 2} y={y - spot.h / 2} width={spot.w} height={spot.h} rx={node.type === "theme" ? spot.h / 2 : 10} className="graph-box" />
          {node.type === "theme" ? <text x={x} y={y} className="graph-box-name"><tspan className="tag">테마 </tspan>{splitLines(name, (spot.w - 26) / 13 - 2.6, 1)[0]}</text> : <BoxText spot={spot} name={name} day={day} />}
        </>
      )}
      {fresh && <g className="graph-fresh"><circle cx={corner.x} cy={corner.y} r={7} /><path d={`M${corner.x - 3.4} ${corner.y}h6.8M${corner.x} ${corner.y - 3.4}v6.8`} /></g>}
    </g>
  );
}

/** 상자와 목록에 적는 날짜. 보고 있는 해와 다르면 해까지 적고, 그날의 사건만 보일 때는 시각을 적는다. */
export const dayText = (day: string | null, at: string): string | null =>
  day === null ? null : day.includes("T") ? timeLabel(secondsOf(day)) : day.slice(0, 4) === at.slice(0, 4) ? shortDay(day) : day;

function BoxText({ spot, name, day }: { spot: Spot & { w: number }; name: string; day: string | null }) {
  const left = spot.x - spot.w / 2 + 10;
  const lines = splitLines(name, (spot.w - 20) / 13, 2);
  return (
    <text className="graph-box-text">
      <tspan x={left} y={spot.y - (lines.length === 1 ? 10 : 17)} className="tag">{spot.node.type === "issue" ? "이슈" : "사건"}{day && ` ${day}`}</tspan>
      {lines.map((line, index) => <tspan key={index} x={left} y={spot.y + (lines.length === 1 ? 9 : index * 16)}>{line}</tspan>)}
    </text>
  );
}

function KeywordName({ item, width }: { item: PlacedKeyword; width: number }) {
  const half = [...item.name].length * 6.6 + 12;
  const x = Math.min(width - half - 4, Math.max(half + 4, item.x));
  const y = item.y < 40 ? item.y + item.r + 20 : item.y - item.r - 18;
  return <g className="graph-keyword-name" pointerEvents="none"><rect x={x - half} y={y - 14} width={half * 2} height={28} rx={8} /><text x={x} y={y}>{item.name}</text></g>;
}
