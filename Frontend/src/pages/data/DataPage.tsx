import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Link } from "@/components/link";
import { TimeLines } from "@/chart/TimeLines";
import { DayPicker, useMarketDays } from "@/components/Calendar";
import { StockName } from "@/components/stock";
import { classes, Empty, InfoTip, Loaded, Problem, Segmented, Skeleton } from "@/components/ui";
import { api, withParams } from "@/lib/api";
import { dayLabel, marketState, momentLabel, sessionSentence, timeLabel } from "@/lib/clock";
import { number, plainPercent, withUnit } from "@/lib/format";
import { marketSocket } from "@/lib/market-socket";
import { useQuery } from "@/lib/query";
import { useStore } from "@/lib/store";
import type { DataStatus } from "@/lib/types";
import { everyMinute } from "./minutes";
import "@/strategy/strategy.css";
import "./data.css";

const AGAIN_MS = 20_000;
const ROWS = 50;

/** 받은 시세의 양과 빠진 곳(FE-DATA-01). 오늘은 20초마다 다시 읽는다. */
export default function DataPage() {
  const [search, setSearch] = useSearchParams();
  const today = useStore(marketState)?.day;
  const saved = useQuery<{ days: string[] }>("/api/data/days", () => api.get<{ days: string[] }>("/api/data/days"), { fresh: 60_000 });
  const days = [...new Set([...(saved.data?.days ?? []), ...(today ? [today] : [])])].sort();
  const day = search.get("day") ?? days.at(-1) ?? null;
  const key = day && withParams("/api/data/status", { day });
  const status = useQuery<DataStatus>(key, () => api.get<DataStatus>(key!), { fresh: 5_000, every: day === today ? AGAIN_MS : undefined });
  return (
    <div className="page data-page">
      <header className="page-head"><h1>데이터 상태</h1></header>
      <SourceCard days={days} />
      <div className="day-line">
        <h2>{day ? `${dayLabel(day)} 시세` : "시세"}</h2>
        {day && <DayPicker value={day} days={days} onChange={(next) => setSearch(next === days.at(-1) ? {} : { day: next }, { replace: true })} />}
      </div>
      {!day && saved.error ? <section className="card"><Problem error={saved.error} onRetry={() => void saved.reload()} /></section>
        : !day ? <section className="card card-pad">{saved.data ? <Empty title="아직 받은 시세가 없어요">시세를 받기 시작하면 날마다 여기에 쌓여요.</Empty> : <Skeleton rows={5} />}</section>
          : (
            <Loaded query={status} rows={9}>
              {(data) => <><AmountCard data={data} /><GapsCard gaps={data.gaps} received={data.totals.ticks > 0} /><SymbolsCard key={data.day} rows={data.symbols.rows} /></>}
            </Loaded>
          )}
    </div>
  );
}

function SourceCard({ days }: { days: string[] }) {
  const link = useStore(marketSocket.link);
  const state = useStore(marketState);
  const ready = useMarketDays().data?.days.filter((item) => item.ready).length;
  const open = link === "open";
  const cut = link === "lost" || link === "refused";
  return (
    <section className="card card-pad source-card">
      <h2><span className={classes("lamp", open ? "on" : cut ? "off" : "warn")} /> {open ? "시세 서버에 연결돼 있어요" : cut ? "시세 서버와 끊겼어요. 다시 연결하고 있어요" : "시세 서버에 연결하고 있어요"}</h2>
      <p className="muted">{sessionSentence(state)}{state && "."}</p>
      <dl className="figures">
        <div><dt>시세가 오는 곳</dt><dd>{state ? (state.source === "sample" ? "시험 시세" : "받은 시세") : "–"}</dd>{state?.source === "sample" && <small>지어낸 회사와 가격이에요</small>}</div>
        <div><dt>마지막 체결</dt><dd>{state?.last_tick_t ? momentLabel(state.last_tick_t) : "–"}</dd></div>
        <div><dt>시세가 있는 날</dt><dd>{number(days.length || null)}일</dd>{days.length > 0 && <small>{dayLabel(days[0], true)}부터</small>}</div>
        <div><dt>백테스트할 수 있는 날</dt><dd>{number(ready ?? null)}일</dd><small>1분봉 저장이 끝난 날</small></div>
      </dl>
    </section>
  );
}

function AmountCard({ data }: { data: DataStatus }) {
  const { totals } = data;
  const minutes = useMemo(() => everyMinute(data.by_minute.rows, data.t), [data]);
  const stored = totals.ticks > 0 ? (totals.stored_ticks / totals.ticks) * 100 : null;
  return (
    <section className="card card-pad">
      <div className="card-head"><h2>받은 양</h2><span className="muted small-text">{data.live ? `${timeLabel(data.t, true)} 기준. ${AGAIN_MS / 1000}초마다 다시 읽어요` : "이날 받은 것 모두"}</span></div>
      <dl className="figures">
        <div><dt>체결</dt><dd>{number(totals.ticks)}건</dd></div>
        <div><dt>호가</dt><dd>{number(totals.orderbooks)}건</dd></div>
        <div><dt>체결이 있던 종목</dt><dd>{number(totals.active_symbols)}개</dd><small>모두 {number(totals.symbols)}개</small></div>
        <div><dt>저장된 체결</dt><dd>{number(totals.stored_ticks)}건</dd><small>{stored === null ? "받은 체결이 없어요" : `받은 것의 ${plainPercent(Math.min(100, stored))}`}</small></div>
        <div><dt>1분봉</dt><dd>{number(totals.minute_bars)}개</dd><small>{totals.minute_ready ? "저장이 끝났어요" : "장이 끝난 뒤 저장해요"}</small></div>
      </dl>
      <h3>1분마다 받은 양 <span className="line-key"><i className="ticks" /> 체결 <i className="books" /> 호가</span></h3>
      {minutes.length > 1 ? (
        <TimeLines
          label="1분마다 받은 체결과 호가의 수" height={200} zero format={(value) => `${number(value)}건`} timeText={(t) => timeLabel(t)}
          series={[
            { name: "체결", color: "orange", points: minutes.map(([t, ticks]) => [t, ticks]) },
            { name: "호가", color: "purple", points: minutes.map(([t, , books]) => [t, books]) },
          ]}
        />
      ) : <Empty title="체결과 호가를 1건씩 저장한 날이 아니에요">1분봉만 있는 날은 1분마다 받은 양을 알 수 없어요.</Empty>}
    </section>
  );
}

const GAP_STATE = { open: { label: "채우는 중", tone: "orange" }, filled: { label: "채웠어요", tone: "green" }, later: { label: "나중에 채워요", tone: "up" } } as const;

function GapsCard({ gaps, received }: { gaps: DataStatus["gaps"]; received: boolean }) {
  const [all, setAll] = useState(false);
  const shown = all ? gaps : gaps?.slice(0, 8);
  return (
    <section className="card card-pad">
      <h2>빠진 구간 {gaps && gaps.length > 0 && <small className="muted">{number(gaps.length)}</small>} <InfoTip>거래소가 알려 주는 누적 거래량이 받은 체결의 합보다 크면 그 사이에 받지 못한 체결이 있다는 뜻이에요. 찾은 구간은 다시 받아 채워요.</InfoTip></h2>
      {gaps === null ? <Empty title="빠진 구간을 알 수 없어요">이날은 빠진 체결을 찾은 기록이 없어요.</Empty>
        : gaps.length === 0 && !received ? <Empty title="견줄 체결이 없어요">체결을 1건씩 저장한 날이 아니라서 빠진 구간을 찾을 수 없어요.</Empty>
        : gaps.length === 0 ? <Empty title="빠진 구간이 없어요">받은 체결의 합이 누적 거래량과 맞아요.</Empty>
          : (
            <>
              <div className="table-scroll">
                <table className="table">
                  <thead><tr><th>종목</th><th>구간</th><th className="num">빠진 거래량</th><th>상태</th></tr></thead>
                  <tbody>
                    {shown!.map((gap) => (
                      <tr key={`${gap.code}:${gap.from_t}:${gap.to_t}:${gap.missing_volume}`}>
                        <td><Link to={`/stock/${gap.code}`}><StockName code={gap.code} name={gap.name} size={28} /></Link></td>
                        <td>{timeLabel(gap.from_t, true)}부터 {timeLabel(gap.to_t, true)}까지</td>
                        <td className="num">{number(gap.missing_volume)}주</td>
                        <td><span className={classes("badge", GAP_STATE[gap.state].tone)}>{GAP_STATE[gap.state].label}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {gaps.length > 8 && <button type="button" className="button small more" onClick={() => setAll(!all)}>{all ? "접기" : `${number(gaps.length - 8)}개 더 보기`}</button>}
            </>
          )}
    </section>
  );
}

type SymbolRow = DataStatus["symbols"]["rows"][number];
type State = SymbolRow[7];
const STATE: Record<State, { label: string; tone: string }> = { ok: { label: "맞아요", tone: "green" }, gap: { label: "어긋나요", tone: "up" }, quiet: { label: "체결 없음", tone: "" } };
const ORDER: State[] = ["gap", "ok", "quiet"];

function SymbolsCard({ rows }: { rows: SymbolRow[] }) {
  const [filter, setFilter] = useState<State | "all">("all");
  const [text, setText] = useState("");
  const [limit, setLimit] = useState(ROWS);
  const countOf = (state: State) => rows.filter((row) => row[7] === state).length;
  const word = text.trim();
  const found = rows
    .filter(([code, name, , , , , , state]) => (filter === "all" || state === filter) && (!word || name.includes(word) || code.startsWith(word)))
    .sort((a, b) => ORDER.indexOf(a[7]) - ORDER.indexOf(b[7]) || b[2] - a[2]);
  return (
    <section className="card card-pad">
      <h2>종목별 상태 <InfoTip>받은 체결의 누적 거래량과 1분봉 거래량의 합이 같고 빠진 구간이 없으면 맞는 것으로 봐요.</InfoTip></h2>
      <div className="table-tools">
        <Segmented
          label="종목의 상태" value={filter} onChange={(value) => { setFilter(value); setLimit(ROWS); }}
          options={[{ value: "all", label: `모두 ${number(rows.length)}` }, ...ORDER.map((state) => ({ value: state, label: `${STATE[state].label} ${number(countOf(state))}` }))]}
        />
        <span className="grow" />
        <input className="input symbol-find" type="search" aria-label="종목 찾기" placeholder="종목 이름이나 코드" value={text} onChange={(event) => { setText(event.target.value); setLimit(ROWS); }} />
      </div>
      {found.length === 0 ? <Empty title="조건에 맞는 종목이 없어요">상태를 바꾸거나 찾는 말을 지워 보세요.</Empty> : (
        <>
          <div className="table-scroll">
            <table className="table">
              <thead><tr><th>종목</th><th className="num">체결</th><th>처음</th><th>마지막</th><th className="num">누적 거래량</th><th className="num">1분봉의 합</th><th>상태</th></tr></thead>
              <tbody>
                {found.slice(0, limit).map(([code, name, ticks, firstT, lastT, total, bars, state]) => (
                  <tr key={code}>
                    <td><Link to={`/stock/${code}`}><StockName code={code} name={name} size={28} /></Link></td>
                    <td className="num">{number(ticks)}건</td>
                    <td>{firstT === null ? "–" : timeLabel(firstT, true)}</td><td>{lastT === null ? "–" : timeLabel(lastT, true)}</td>
                    <td className="num">{withUnit(total, "주")}</td><td className="num">{withUnit(bars, "주")}{total !== null && bars && total !== bars ? <small>차이 {number(Math.abs(total - bars))}주</small> : null}</td>
                    <td><span className={classes("badge", STATE[state].tone)}>{STATE[state].label}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {found.length > limit && <button type="button" className="button small more" onClick={() => setLimit(limit + ROWS)}>{number(found.length - limit)}개 남음, 더 보기</button>}
        </>
      )}
    </section>
  );
}
