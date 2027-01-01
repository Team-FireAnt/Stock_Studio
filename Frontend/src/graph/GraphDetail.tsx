import type { ReactNode } from "react";
import { OutLink } from "@/components/link";
import { Icon } from "@/components/Icon";
import { Avatar, InfoTip } from "@/components/ui";
import { dayLabel, momentLabel, secondsOf, shortDay } from "@/lib/clock";
import { number, percent, plainPercent, toneOf } from "@/lib/format";
import { useLiveStock } from "@/lib/stocks";
import type { Contract, EventDetail, Graph, GraphEdge, IssueDetail, MovementPair, NodeType, Relations, ThemeDetail } from "@/lib/types";
import { codeOf, edgeKey, kindName, nameIn, neighborsOf, pairWith, storyDay, typeOf, type Neighbor } from "./model";
import type { Marks } from "./Picture";

const TYPES: Record<NodeType, string> = { company: "회사", event: "사건", issue: "이슈", theme: "테마" };
// 세기는 선의 굵기로 보여 준다. 숫자의 뜻을 한마디로 적을 수 있는 것만 글로도 적는다.
const STRENGTHS: Record<string, string> = { co_movement: "하루 등락률의 상관계수", theme: "테마 평균과의 상관계수", related: "연관 점수", co_mention: "기사에 함께 나온 비율" };
export const strengthText = ({ kind, strength }: GraphEdge): string | null => (STRENGTHS[kind] && strength !== null ? `${STRENGTHS[kind]} ${number(strength, 2)}` : null);
const UNKNOWN_TEXT = "모름";

/** 원문이 있으면 카드 전체가 링크다(FE-GRAPH-07). */
function SourceCard({ link, children }: { link: string | null; children: ReactNode }) {
  return link ? <OutLink className="source-card" href={link} title="원문을 새 창에서 열어요">{children}</OutLink> : <div className="source-card">{children}</div>;
}

export function hitRate(pair: MovementPair | null): { hits: number; days: number; rate: number | null } {
  const hits = pair?.hit_days.length ?? 0;
  const days = hits + (pair?.miss_days.length ?? 0);
  return { hits, days, rate: days > 0 ? Math.round((hits / days) * 100) : null };
}

const known = (day: string | null) => (day ? `${day}부터 알려진 관계` : "언제부터인지 몰라요");
const Between = ({ graph, from, to, children }: { graph: Graph; from: string; to: string; children: ReactNode }) => <p>{nameIn(graph, from)} <Icon name="right" size={14} /> {nameIn(graph, to)} {children}</p>;

/** 고른 선의 설명. 켜 둔 종류만이 아니라 둘 사이의 관계를 모두 적는다. */
export function LinkDetail({ graph, id, relations, past, waiting, marks, onBack }: {
  graph: Graph; id: string; relations: Relations | undefined; past: boolean; waiting: boolean; marks?: Marks; onBack: () => void;
}) {
  const neighbor = neighborsOf(graph, () => true).find((item) => item.node.id === id);
  const code = codeOf(id);
  const live = useLiveStock(code, !past);
  if (!neighbor) return null;
  const name = nameIn(graph, id);
  const isPair = graph.center.type === "company" && code !== null && codeOf(graph.center.id) !== null;
  return (
    <>
      <div className="detail-head">
        {typeOf(id) === "company" ? <Avatar code={code ?? id} name={name} size={36} /> : <span className="badge">{TYPES[typeOf(id)]}</span>}
        <b>{name}</b><span className="grow" />
        {code && !past && <b className={toneOf(live?.change_pct)}>{percent(live?.change_pct)}</b>}
        <button type="button" className="icon-button" aria-label={`${nameIn(graph, graph.center.id)} 설명으로`} title="가운데 것의 설명으로" onClick={onBack}><Icon name="close" size={16} /></button>
      </div>
      <div className="detail-part">
        {neighbor.edges.map((edge) => <EdgeCard key={edgeKey(edge)} graph={graph} edge={edge} waiting={waiting} marks={marks} />)}
        {isPair && <Words relations={relations} center={graph.center.id} other={id} />}
      </div>
      {isPair && <PairRecord graph={graph} neighbor={neighbor} relations={relations} />}
    </>
  );
}

function EdgeCard({ graph, edge, waiting, marks }: { graph: Graph; edge: GraphEdge; waiting: boolean; marks?: Marks }) {
  const label = edge.label ?? kindName(edge.kind, graph.center.type);
  const strength = strengthText(edge);
  const key = edgeKey(edge);
  return (
    <SourceCard link={edge.link}>
      {edge.directed ? <Between graph={graph} from={edge.from} to={edge.to}><b>{label}</b>{edge.kind === "supply" && " 납품"}</Between> : <p><b>{label}</b></p>}
      <small>
        {marks?.reason.has(key) && <>전략의 조건에 쓴 관계예요<br /></>}
        {edge.source && <>출처 {edge.source}<br /></>}
        {strength && <>{strength}<br /></>}
        {marks?.gone.has(key) ? "이때는 이미 끝난 관계예요" : edge.since || !waiting ? <>{known(edge.since)}{marks?.fresh.has(key) && ", 되짚는 기간에 새로 생김"}</> : null}
      </small>
    </SourceCard>
  );
}

const between = (center: string, other: string) => ({ from, to }: Contract | { from: string; to: string }) => {
  const [a, b] = [codeOf(center), codeOf(other)];
  return (from === a && to === b) || (from === b && to === a);
};

function Words({ relations, center, other }: { relations: Relations | undefined; center: string; other: string }) {
  const words = (relations?.keywords ?? []).filter((keyword) => keyword.contracts.some(between(center, other)));
  return words.length > 0 ? <div className="chip-row">{words.map(({ name }) => <span key={name} className="badge">{name}</span>)}</div> : null;
}

/** 두 상장사 사이의 살아 있는 계약과 함께 움직인 기록(FE-GRAPH-06, 08). */
function PairRecord({ graph, neighbor, relations }: { graph: Graph; neighbor: Neighbor; relations: Relations | undefined }) {
  const { center } = graph;
  const { id } = neighbor.node;
  if (!relations) return <div className="detail-part"><span className="spinner" /></div>;
  const contracts = relations.contracts?.filter(between(center.id, id)) ?? null;
  const pair = pairWith(relations, center.id, id);
  const { hits, days, rate } = hitRate(pair);
  const isPriceOnly = contracts?.length === 0 && neighbor.edges.some((edge) => edge.kind === "co_movement") && !neighbor.edges.some((edge) => edge.kind === "supply");
  return (
    <>
      <div className="detail-part">
        <h3>살아 있는 계약 {contracts === null ? UNKNOWN_TEXT : `${number(contracts.length)}건`}</h3>
        {contracts?.map((contract, index) => (
          <SourceCard key={`${contract.link}:${index}`} link={contract.link}>
            <Between graph={graph} from={`company:${contract.from}`} to={`company:${contract.to}`}>{contract.content}</Between>
            <small>{contract.content === null && <>공시에 무엇을 파는지 적혀 있지 않아요<br /></>}{contract.since ? `${contract.since}부터 알려짐` : "언제부터인지 몰라요"}</small>
          </SourceCard>
        ))}
        {contracts?.length === 0 && <p className="muted small-text">지금 살아 있는 계약은 공시에 없어요.{isPriceOnly && " 두 회사가 이어진 근거는 주가뿐이에요."}</p>}
      </div>
      {(pair || neighbor.edges.some((edge) => edge.kind === "supply")) && (
        <div className="detail-part">
          <h3>함께 움직인 기록 <InfoTip>{`${nameIn(graph, center.id)}의 주가가 3% 이상 오른 날 가운데, ${nameIn(graph, id)}도 시장 평균보다 더 오른 날의 수예요.${relations.co_movement ? ` 최근 ${relations.co_movement.window_days}거래일에서 셌어요.` : ""} 지난 기록일 뿐이고, 앞으로도 그렇다는 뜻은 아니에요.`}</InfoTip></h3>
          {rate === null ? <p className="muted small-text">{pair ? "그동안 3% 이상 오른 날이 없어서 셀 수 없어요." : "아직 셀 만큼 기록이 모이지 않았어요."}</p> : (
            <p className="movement"><strong>{rate}<small>%</small></strong><span><b>{days}</b>일 중 <b>{hits}</b>일</span></p>
          )}
        </div>
      )}
    </>
  );
}

// ------------------------------------------------------------------ 가운데 것의 설명

export function CenterDetail({ graph, past, waiting, onCenter }: { graph: Graph; past: boolean; waiting: boolean; onCenter: (id: string) => void }) {
  const { center } = graph;
  const code = codeOf(center.id);
  const live = useLiveStock(code, !past);
  const name = nameIn(graph, center.id);
  return (
    <>
      <div className="detail-head">
        {center.type === "company" ? <Avatar code={code ?? center.id} name={name} size={36} /> : <span className="badge">{TYPES[center.type]}</span>}
        <b>{name}</b><span className="grow" />
        {code && !past && <b className={toneOf(live?.change_pct)}>{percent(live?.change_pct)}</b>}
      </div>
      {center.detail === null ? <p className="detail-note muted">{waiting ? "막대가 멈추면 그때의 설명이 나와요." : "이때는 아직 알려지지 않아서 적을 것이 없어요."}</p>
        : center.type === "event" ? <EventPart detail={center.detail} />
          : center.type === "issue" ? <IssuePart detail={center.detail} />
            : center.type === "theme" ? <ThemePart detail={center.detail} />
              : <div className="detail-part"><dl className="kv info-list"><dt>종목 코드</dt><dd>{center.detail.code ?? "국내 상장사가 아니에요"}</dd><dt>최근 사건</dt><dd>{center.detail.recent_event_count === null ? UNKNOWN_TEXT : `${number(center.detail.recent_event_count)}건`}</dd></dl></div>}
      {center.type === "issue" && <Timeline graph={graph} onCenter={onCenter} />}
      <p className="detail-note muted small-text">선을 누르면 둘 사이의 관계가, 상자를 누르면 그것을 가운데로 한 그림이 나와요.</p>
    </>
  );
}

const CHECKED: Record<string, string> = { body: "본문으로 확인함", summary: "요약으로 확인함", disclosure: "공시로 확인함" };

function EventPart({ detail }: { detail: EventDetail }) {
  const { known_at: knownAt, article_count: articles, usual_ratio: ratio, sources } = detail;
  return (
    <>
      <div className="detail-part">
        <div className="chip-row">
          {detail.kind && <span className="badge">{detail.kind}</span>}
          {detail.stage && <span className="badge">{detail.stage}</span>}
          {detail.checked === false ? <span className="badge orange">확인 중</span> : detail.checked_by && <span className="badge">{CHECKED[detail.checked_by] ?? "확인함"}</span>}
        </div>
        <dl className="kv info-list">
          <dt>알려진 때</dt><dd>{knownAt ? momentLabel(secondsOf(knownAt)) : UNKNOWN_TEXT}</dd>
          <dt>기사</dt><dd>{articles === null ? UNKNOWN_TEXT : `${number(articles)}건`}</dd>
          <dt>주인공 회사의 하루 소식</dt><dd>{ratio === null ? "평소와 견줄 수 없어요" : ratio === 0 ? "그날 기사가 없었어요" : `평소의 ${number(ratio, 1)}배`}</dd>
        </dl>
      </div>
      <div className="detail-part">
        <h3>기사와 공시</h3>
        {sources === null ? <p className="muted small-text">기사와 공시를 읽지 못했어요.</p> : sources.length === 0 ? <p className="muted small-text">받아 둔 기사나 공시가 없어요.</p> : sources.map((source) => (
          <SourceCard key={`${source.link}:${source.time}:${source.title}`} link={source.link}>
            <p>{source.title}</p>
            <small>{source.type}{source.press && ` · ${source.press}`} · {momentLabel(secondsOf(source.time))}</small>
          </SourceCard>
        ))}
      </div>
    </>
  );
}

function IssuePart({ detail }: { detail: IssueDetail }) {
  return (
    <div className="detail-part">
      <dl className="kv info-list">
        <dt>시작한 날</dt><dd>{detail.started_on ? dayLabel(detail.started_on, true) : UNKNOWN_TEXT}</dd>
        <dt>마지막 소식</dt><dd>{detail.last_news_at ? momentLabel(secondsOf(detail.last_news_at)) : UNKNOWN_TEXT}</dd>
      </dl>
      {detail.articles_by_day && detail.articles_by_day.length > 0 && <ArticleDays days={detail.articles_by_day} />}
    </div>
  );
}

const DAYS_SHOWN = 60;

/** 날짜별 기사 수. 세지 못한 날은 비워 두지 않고 옅은 줄로 둔다. */
function ArticleDays({ days }: { days: { day: string; count: number | null }[] }) {
  const shown = days.slice(-DAYS_SHOWN);
  const most = Math.max(1, ...shown.map((item) => item.count ?? 0));
  const total = shown.reduce((sum, item) => sum + (item.count ?? 0), 0);
  const unknown = shown.filter((item) => item.count === null).length;
  if (unknown === shown.length) return <p className="article-days muted">날짜별 기사 수는 아직 몰라요. 그때의 기사를 모으지 않았어요.</p>;
  return (
    <figure className="article-days" aria-label={`최근 ${shown.length}일 동안 기사 ${total}건`}>
      <figcaption>날짜별 기사 수 <small className="muted">최근 {shown.length}일에 {number(total)}건{unknown > 0 && `, ${unknown}일은 모름`}</small></figcaption>
      <div className="bars">
        {shown.map(({ day, count }) => <i key={day} title={`${day}  ${count === null ? UNKNOWN_TEXT : `${count}건`}`} className={count === null ? "unknown" : undefined} style={{ height: count === null ? "100%" : count === 0 ? "1px" : `${(count / most) * 100}%` }} />)}
      </div>
      <p className="muted"><span>{shortDay(shown[0].day)}</span><span>하루 최대 {number(most)}건</span><span>{shortDay(shown.at(-1)!.day)}</span></p>
    </figure>
  );
}

/** 이슈의 사건을 시간 차례로(관계 명세 10.1). */
function Timeline({ graph, onCenter }: { graph: Graph; onCenter: (id: string) => void }) {
  const events = neighborsOf(graph, (kind) => kind === "part_of");
  if (events.length === 0) return null;
  return (
    <div className="detail-part">
      <h3>사건의 차례</h3>
      <ol className="timeline">
        {events.map((event) => <li key={event.node.id}><button type="button" onClick={() => onCenter(event.node.id)}><small className="muted">{storyDay(graph, event.node.id) ?? "날짜 모름"}</small>{nameIn(graph, event.node.id)}</button></li>)}
      </ol>
    </div>
  );
}

function ThemePart({ detail }: { detail: ThemeDetail }) {
  return (
    <div className="detail-part">
      <dl className="kv info-list">
        <dt>평균 등락률 <InfoTip>이 테마에 든 회사들의 등락률을 그대로 평균 낸 값이에요. 이미 끝난 마지막 거래일의 값이에요.</InfoTip></dt><dd className={toneOf(detail.average_change)}>{detail.average_change === null ? UNKNOWN_TEXT : percent(detail.average_change)}</dd>
        <dt>오른 회사</dt><dd>{detail.risen_percent === null ? UNKNOWN_TEXT : plainPercent(detail.risen_percent)}</dd>
        <dt>출처</dt><dd>{detail.source ?? UNKNOWN_TEXT}</dd>
      </dl>
    </div>
  );
}
