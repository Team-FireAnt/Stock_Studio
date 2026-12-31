import { useEffect, useMemo, useState } from "react";
import { api, withParams } from "@/lib/api";
import { addDays, dayOf, dayStart, isoOf, momentLabel, shortDay, timeLabel } from "@/lib/clock";
import { useQuery, type Query } from "@/lib/query";
import { nameOf } from "@/lib/stocks";
import type { GraphChanges, GraphNode } from "@/lib/types";
import { useGraph, useMore, usePath, useRelations, type More, type Path } from "./data";
import { GraphView } from "./GraphView";
import {
  codeOf, companyId, edgeKey, eventsAround, eventsBetween, everShown, graphOf, issuesIn, MORE, PER_KIND, pictureAt, readLog, type DayEvent, type PastLog, type Take,
} from "./model";
import type { Marks } from "./Picture";

// 디버거의 지식 그래프(관계 명세 10.3, 10.5). 거래를 열 때 바뀐 것의 목록을 한 번 받아 두고,
// 막대를 움직이면 그 목록에서 멈춘 순간까지만 적용한다. 목록에 없는 설명만 막대가 멈췄을 때 따로 묻는다.

const DAYS_BEFORE = 30; // 관계 명세의 `debugger_days_before`
const SETTLE_MS = 250;
const HOUR = 3_600_000;

export interface PastGraphProps {
  code: string;
  /** 기준 종목. 거래한 종목과 다를 때만 준다. */
  leader: string | null;
  /** 전략이 관계를 조건으로 쓰는지. 코드를 읽지 못해 모르면 null이다. */
  usesRelations: boolean | null;
  /** 산 때와 판 때. 아직 팔지 않았으면 기간의 끝이다. */
  buyT: number; sellT: number;
  /** 멈춘 봉이 끝난 시각. */
  t: number; playing: boolean;
}

export function PastGraph(props: PastGraphProps) {
  const { code, t, playing } = props;
  const home = companyId(code);
  const path = usePath(home);
  const settled = useSettled(t, playing);
  const known = settled <= t ? settled : null; // 막대를 뒤로 옮긴 직후에는 앞선 순간의 답을 쓰지 않는다
  return path.center === home ? <Home {...props} path={path} home={home} settled={known} /> : <Elsewhere path={path} settled={known} t={t} />;
}

/** 막대가 멈춘 때. 움직이는 동안에는 앞서 멈춘 때를 그대로 준다. */
function useSettled(t: number, playing: boolean): number {
  const [settled, setSettled] = useState(t);
  useEffect(() => {
    if (playing || settled === t) return;
    const timer = setTimeout(() => setSettled(t), SETTLE_MS);
    return () => clearTimeout(timer);
  }, [t, playing, settled]);
  return settled;
}

// ------------------------------------------------------------------ 거래한 종목이 가운데일 때

function Home({ path, home, settled, leader, usesRelations, buyT, sellT, t }: PastGraphProps & { path: Path; home: string; settled: number | null }) {
  const [from, to] = rangeFor(t, buyT, sellT);
  const { data: log, error, reload } = useLogs([home], from, to);
  const main = log?.[0];
  const [more, showMore] = useMore(home);
  const isDayOnly = usesRelations === false;
  const picture = useMemo(() => main && pictureAt(main, t), [main, t]);
  // `/graph`는 종류마다 몇 개만 준다. 그림에는 있는데 빠질 수 있는 종류의 설명까지 받는다.
  const extra = [...(usesRelations ? ["supply"] : []), ...["issue", "subject"].filter((kind) => [...(picture?.edges.values() ?? [])].some((edge) => edge.value.kind === kind))];
  const asked: More = { ...Object.fromEntries(extra.map((kind) => [kind, MORE])), ...more };
  const at = settled === null ? undefined : isoOf(settled);
  const answer = useGraph(at === undefined || isDayOnly ? null : home, at, asked).data;
  const relations = useRelations(settled === null || isDayOnly ? null : codeOf(home), settled ?? undefined).data;
  const issues = useMemo(() => (isDayOnly && main ? issuesIn(main) : []), [isDayOnly, main]);
  const stories = useLogs(issues, from, to);

  const reason = useMemo(() => reasonKeys(home, usesRelations ? leader : null), [home, leader, usesRelations]);
  const take = useMemo((): Take => ({ most: (kind) => Math.max(PER_KIND, more[kind] ?? 0), keep: reason }), [more, reason]);
  const ever = useMemo(() => (main ? new Set(everShown(main, buyT, () => true, take).flatMap((item) => item.edges.map(edgeKey))) : new Set<string>()), [main, buyT, take]);
  const slots = useMemo(() => (main ? (isOn: (kind: string) => boolean) => everShown(main, buyT, isOn, take) : undefined), [main, buyT, take]);
  const marks = useMemo((): Marks | undefined => picture && {
    fresh: new Set([...picture.edges].filter(([, edge]) => edge.since > 0).map(([key]) => key)), gone: new Set([...picture.gone.keys()].filter((key) => ever.has(key))), reason,
  }, [picture, ever, reason]);
  const graph = useMemo(() => {
    if (!main || !picture || !marks) return undefined;
    const ghosts = [...picture.gone].filter(([key]) => marks.gone.has(key)).map(([, edge]) => edge.value);
    const made = graphOf(main, picture, isoOf(t), answer, take, ghosts);
    return { ...made, center: { ...made.center, name: made.center.name ?? nameOf(codeOf(home)!) } };
  }, [main, picture, marks, t, answer, take, home]);

  const caption = `${momentLabel(t)}까지 알려진 것`;
  if (isDayOnly) {
    const isReady = main && (issues.length === 0 || stories.data);
    const events = isReady ? eventsBetween([main, ...(stories.data ?? [])], dayStart(dayOf(t - 1)), t) : [];
    const center: GraphNode = { id: home, type: "company", name: nameOf(codeOf(home)!) };
    const only = isReady ? main.edges === null ? { ...eventsAround(center, [], isoOf(t)), nodes: null, edges: null, counts: null } : eventsAround(center, events, isoOf(t)) : undefined;
    return (
      <GraphView
        path={path} graph={only} error={error ?? stories.error} onRetry={() => void Promise.all([reload(), stories.reload()])} relations={undefined} past compact caption={caption} onMore={() => undefined}
        notice={<p className="graph-notice">이 전략은 지식 그래프를 조건으로 쓰지 않아서 이날 알려진 사건만 보여 드려요. 이 사건 때문에 사거나 판 것은 아니에요.</p>}
        only={<DayEvents events={events} day={dayOf(t - 1)} onCenter={path.go} />}
      />
    );
  }
  return (
    <GraphView
      path={path} graph={graph} error={error} onRetry={() => void reload()} relations={relations} past waiting={answer === undefined} compact caption={caption} onMore={showMore} slots={slots} marks={marks}
      notice={<p className="graph-notice">새로 생긴 것과 끝난 것은 {shortDay(dayOf(from))}부터 견준 거예요.</p>}
    />
  );
}

/** 목록을 받을 기간. 산 날의 30일 전부터 판 날까지다. 막대가 그 바깥이면 그날까지의 것을 새로 받는다. */
function rangeFor(t: number, buyT: number, sellT: number): [from: number, to: number] {
  const start = (moment: number) => dayStart(addDays(dayOf(moment - 1), -DAYS_BEFORE));
  const end = (moment: number) => dayStart(addDays(dayOf(moment - 1), 1)) - 1;
  const [from, to] = [start(buyT), end(sellT)];
  return t >= from && t <= to ? [from, to] : [start(t), end(t)];
}

/** 바뀐 것의 목록. 지난 일이라 한 번 받으면 다시 묻지 않는다. */
function useLogs(ids: string[], from: number, to: number): Query<PastLog[]> {
  const params = { from: isoOf(from), to: isoOf(to) };
  return useQuery<PastLog[]>(ids.length === 0 ? null : withParams("/api/graph/changes", { id: ids.join(), ...params }),
    () => Promise.all(ids.map(async (id) => readLog(id, await api.get<GraphChanges>("/api/graph/changes", { id, ...params })))), { fresh: HOUR });
}

/** 전략의 조건에 쓴 선. 기준 종목과의 납품 관계다. */
const reasonKeys = (home: string, leader: string | null): Set<string> =>
  new Set(leader === null ? [] : [{ from: home, to: companyId(leader) }, { from: companyId(leader), to: home }].map((edge) => edgeKey({ ...edge, kind: "supply" })));

function DayEvents({ events, day, onCenter }: { events: DayEvent[]; day: string; onCenter: (id: string) => void }) {
  return (
    <div className="detail-part">
      <h3>{shortDay(day)}에 알려진 사건</h3>
      {events.length === 0 ? <p className="muted small-text">이때까지 알려진 사건이 없어요.</p> : (
        <ol className="timeline">
          {events.map(({ node, t, isNew }) => (
            <li key={node.id}><button type="button" onClick={() => onCenter(node.id)}><small className="muted">{[timeLabel(t), node.stage, !isNew && "내용이 달라짐"].filter(Boolean).join(" · ")}</small>{node.name ?? "이름 모름"}</button></li>
          ))}
        </ol>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 다른 것을 가운데로 옮겼을 때

/** 막대가 멈춘 순간의 그림을 서버에 묻는다. 재생하는 동안에는 마지막으로 멈춘 순간의 그림을 둔다. */
function Elsewhere({ path, settled, t }: { path: Path; settled: number | null; t: number }) {
  const { center } = path;
  const [more, showMore] = useMore(center);
  const at = settled === null ? undefined : isoOf(settled);
  const query = useGraph(at === undefined ? null : center, at, more);
  const relations = useRelations(settled === null ? null : codeOf(center), settled ?? undefined);
  return <GraphView path={path} graph={query.data} error={query.error} onRetry={() => void query.reload()} relations={relations.data} past compact caption={`${momentLabel(settled ?? t)}까지 알려진 것`} onMore={showMore} />;
}
