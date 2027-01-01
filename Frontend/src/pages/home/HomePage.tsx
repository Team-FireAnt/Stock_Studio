import { useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { Link, OutLink } from "@/components/link";
import { Icon } from "@/components/Icon";
import { Star, StockName } from "@/components/stock";
import { classes, InfoTip, Problem, Skeleton, Sparkline } from "@/components/ui";
import { api, withParams } from "@/lib/api";
import { dayLabel, dayOf, marketState, timeLabel } from "@/lib/clock";
import { number, percent, short, shortWon, toneOf } from "@/lib/format";
import { marketSocket, mergeIndices } from "@/lib/market-socket";
import { useQuery } from "@/lib/query";
import { useVisible } from "@/lib/settings";
import { rememberStocks, useLiveStock } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import type { IndexValue, RankingAnswer, RankingRow, ThemesAnswer } from "@/lib/types";
import { guideClosed, isFiltered, nextSort, readFilters, serverRanking, sortRows, writeFilters, type Filters, type Sort, type SortKey } from "./filters";
import { RankingFilters } from "./RankingFilters";
import { RowDetail } from "./RowDetail";
import "./home.css";

export default function HomePage() {
  const closed = useStore(guideClosed);
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => readFilters(params), [params]);
  const setFilters = (next: Filters) => setParams(writeFilters(next), { replace: true });
  const ranking = useRef<HTMLElement>(null);
  const themes = useQuery<ThemesAnswer>("/api/themes", () => api.get<ThemesAnswer>("/api/themes"), { every: 15_000, persist: true });
  return (
    <div className="page home">
      {!closed && <Guide />}
      <div className="home-cards">
        <MarketCard />
        <ThemeCard answer={themes} chosen={filters.theme} onChoose={(theme) => {
          setFilters({ ...filters, theme });
          ranking.current?.scrollIntoView({ behavior: "smooth", block: "start" });
        }} />
      </div>
      <section ref={ranking} className="card ranking" aria-label="순위">
        <Ranking filters={filters} onChange={setFilters} themes={themes.data?.themes ?? null} />
      </section>
    </div>
  );
}

const STEPS = [
  { title: "시장 보기", text: "많이 움직인 종목을 봐요", to: "/" },
  { title: "전략 만들기", text: "사고팔 조건을 정해요", to: "/strategies/new" },
  { title: "백테스트", text: "지난 시세에서 돌려 봐요", to: "/backtests" },
  { title: "전략 켜기", text: "가짜 돈으로 사고팔아 봐요", to: "/strategies" },
];

/** 처음 온 사람에게 보여 주는 네 단계(FE-HOME-01). */
function Guide() {
  return (
    <nav className="card guide" aria-label="처음 쓰는 순서">
      {STEPS.map((step, index) => (
        <Link key={step.title} to={step.to} className={classes("guide-step", index === 0 && "now")}>
          <span className="guide-number">{index + 1}</span>
          <span><strong>{step.title}</strong><small>{step.text}</small></span>
        </Link>
      ))}
      <button type="button" className="icon-button" aria-label="안내 닫기" onClick={() => guideClosed.set(true)}><Icon name="close" /></button>
    </nav>
  );
}

async function readIndices(): Promise<IndexValue[]> {
  const { indices } = await api.get<{ indices: IndexValue[] }>("/api/indices");
  marketSocket.indices.set((now) => mergeIndices(now, indices));
  return indices;
}

/** 지수의 값은 실시간으로 오고, 하루의 선과 종목 수와 거래대금은 30초마다 다시 읽는다(FE-HOME-02). */
function MarketCard() {
  const query = useQuery<IndexValue[]>("/api/indices", readIndices, { every: 30_000, persist: true });
  const live = useStore(marketSocket.indices);
  const indices = live.length > 0 ? live : query.data ?? [];
  return (
    <section className="card card-pad market-card">
      <h2>시장 흐름</h2>
      {query.error !== null && <Problem error={query.error} onRetry={() => void query.reload()} title="시장 흐름을 새로 읽지 못했어요" />}
      <div className="market-indices">
        {([["KOSPI", "코스피"], ["KOSDAQ", "코스닥"]] as const).map(([code, label]) => (
          <IndexView key={code} code={code} label={label} index={indices.find((item) => item.name === code)} />
        ))}
      </div>
    </section>
  );
}

function IndexView({ code, label, index }: { code: string; label: string; index: IndexValue | undefined }) {
  const values = useMemo(() => index?.spark?.map(([, value]) => value) ?? null, [index?.spark]);
  const base = index?.value != null && index.change != null ? index.value - index.change : null;
  const { up = null, down = null, flat = null } = index ?? {};
  const total = (up ?? 0) + (down ?? 0) + (flat ?? 0);
  return (
    <div className="index-view">
      <Link to={`/index/${code.toLowerCase()}`} className="index-link" aria-label={`${label} 지수 차트 보기`}>
        <div className="index-line">
          <div><h3>{label}</h3><strong className={classes("index-change", toneOf(index?.change_pct))}>{percent(index?.change_pct)}</strong></div>
          <div className="right"><span className="muted">지수</span><b>{number(index?.value, 2)}</b></div>
        </div>
        <Sparkline values={values} base={base} width={300} height={44} tone={toneOf(index?.change_pct)} />
      </Link>
      {up !== null && total > 0 ? (
        <>
          <div className="breadth" aria-hidden="true">
            <i className="up" style={{ flexGrow: up }} /><i className="flat" style={{ flexGrow: flat ?? 0 }} /><i className="down" style={{ flexGrow: down ?? 0 }} />
          </div>
          <div className="index-counts"><span className="up">오름 {number(up)}</span><span className="muted">그대로 {number(flat)}</span><span className="down">내림 {number(down)}</span></div>
        </>
      ) : <p className="muted small-text">오르고 내린 종목 수를 아직 몰라요</p>}
      <p className="muted small-text">거래대금 <b className="soft">{shortWon(index?.value_traded)}</b></p>
    </div>
  );
}

function ThemeCard({ answer, chosen, onChoose }: { answer: ReturnType<typeof useQuery<ThemesAnswer>>; chosen: string | null; onChoose: (theme: string | null) => void }) {
  const [all, setAll] = useState(false);
  const themes = useMemo(() => [...(answer.data?.themes ?? [])].sort((a, b) => (b.change_pct ?? -Infinity) - (a.change_pct ?? -Infinity)), [answer.data]);
  const shown = all ? themes : themes.slice(0, 8);
  return (
    <section className="card card-pad theme-card">
      <div className="card-head"><h2>테마</h2><span className="note">평균 등락률과 오른 종목 수</span><span className="grow" />
        {themes.length > 8 && <button type="button" className="text-button" onClick={() => setAll((now) => !now)}>{all ? "접기" : `모두 보기 ${themes.length}`}</button>}
      </div>
      {!answer.data && (answer.error ? <Problem error={answer.error} onRetry={() => void answer.reload()} /> : <Skeleton rows={4} height={28} />)}
      {answer.data?.themes === null && <div className="empty"><strong>테마를 아직 받지 못했어요</strong></div>}
      {answer.data?.themes?.length === 0 && <div className="empty"><strong>등록된 테마가 없어요</strong></div>}
      <ul className="themes">
        {shown.map((theme) => (
          <li key={theme.id}>
            <button type="button" aria-pressed={chosen === theme.id} onClick={() => onChoose(chosen === theme.id ? null : theme.id)}>
              <span className="grow ellipsis">{theme.name}</span>
              <span className="muted">{theme.up}/{theme.up + theme.down + theme.flat}</span>
              <b className={toneOf(theme.change_pct)}>{percent(theme.change_pct)}</b>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

const LIMIT = 100;
/** 서버가 한 번에 주는 가장 많은 종목 수. 화면에서 줄을 세울 때는 거른 종목을 모두 받는다. */
const ALL = 3000;

function Ranking({ filters, onChange, themes }: { filters: Filters; onChange: (next: Filters) => void; themes: Parameters<typeof RankingFilters>[0]["themes"] }) {
  const state = useStore(marketState);
  const [open, setOpen] = useState<string | null>(null);
  const [holding, setHolding] = useState(false);
  const { sort } = filters;
  const chosen = useMemo(() => ({
    market: filters.market ?? undefined, theme: filters.theme ?? undefined,
    change_min: filters.change[0] ?? undefined, change_max: filters.change[1] ?? undefined,
    value_min: filters.value[0] ?? undefined, value_max: filters.value[1] ?? undefined,
    price_min: filters.price[0] ?? undefined, price_max: filters.price[1] ?? undefined,
  }), [filters]);
  const closed = state?.session === "closed";
  const read = async (params: Record<string, string | number | undefined>) => {
    const answer = await api.get<RankingAnswer>("/api/ranking", params);
    rememberStocks(answer.rows);
    return answer;
  };

  const by = serverRanking(sort);
  const topParams = { ...chosen, by: by ?? undefined, limit: LIMIT };
  const top = useQuery<RankingAnswer>(by ? withParams("/api/ranking", topParams) : null, () => read(topParams), { every: closed ? 60_000 : 5_000, persist: true });
  // 오름과 내림은 오르거나 내린 종목만 와서, 100개가 안 되면 나머지 종목을 잇지 못한다. 그때도 모두 받아 세운다.
  const lacking = sort.key === "change" && top.data !== undefined && top.data.total < LIMIT;
  const allParams = { ...chosen, by: "value", limit: ALL };
  const all = useQuery<RankingAnswer>(by === null || lacking ? withParams("/api/ranking", allParams) : null, () => read(allParams), { every: closed ? 60_000 : 30_000 });
  const sorted = useMemo(() => (all.data ? { ...all.data, rows: sortRows(all.data.rows, sort).slice(0, LIMIT) } : undefined), [all.data, sort]);
  const query = by === null || lacking ? all : top;
  const data = by === null || lacking ? sorted : top.data;
  const key = `${withParams("/api/ranking", chosen)} ${sort.key} ${sort.desc}`;

  // 조건을 바꾸는 동안 표가 비지 않게 앞의 답을 그대로 둔다.
  const last = useRef<RankingAnswer | null>(null);
  if (data) last.current = data;
  const answer = data ?? last.current;
  const rows = useHeldOrder(answer?.rows ?? NO_ROWS, holding && data !== undefined, key);
  const onSort = (name: SortKey) => onChange({ ...filters, sort: nextSort(sort, name) });

  return (
    <>
      <div className="ranking-head">
        <h2>종목</h2>
        {answer && <span className="muted">{number(answer.total)}종목{answer.t !== null && <>&ensp;{dayLabel(dayOf(answer.t))} {timeLabel(answer.t)} 기준</>}</span>}
      </div>
      <RankingFilters filters={filters} onChange={onChange} themes={themes} />
      <div className={classes("rank-table", !data && answer && "stale")} role="table" aria-label="순위 표" onPointerEnter={(event) => event.pointerType === "mouse" && setHolding(true)} onPointerLeave={() => setHolding(false)}>
        <div className="rank-row rank-head" role="row">
          <span role="columnheader">관심</span><span role="columnheader">종목</span>
          <span role="columnheader" className="right">현재가</span>
          <SortHead name="change" label="등락률" sort={sort} onSort={onSort} />
          <SortHead name="value" label="거래대금" sort={sort} onSort={onSort} />
          <SortHead name="volume" label="거래량" sort={sort} onSort={onSort} />
          <span role="columnheader" className="rank-spark">하루 흐름</span>
          <span role="columnheader" className="rank-event">함께 있던 일 <InfoTip>그날 나온 뉴스와 공시예요. 주가가 움직인 까닭이라는 뜻은 아니에요.</InfoTip></span>
          <span role="columnheader"><span className="visually-hidden">펼치기</span></span>
        </div>
        {rows.map((row) => (
          <Row key={row.code} row={row} open={open === row.code} onToggle={() => setOpen((now) => (now === row.code ? null : row.code))} />
        ))}
        {!answer && (query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <div className="card-pad"><Skeleton rows={8} height={36} /></div>)}
        {answer && rows.length === 0 && (
          <div className="empty"><strong>조건에 맞는 종목이 없어요</strong>{isFiltered(filters) && <span>조건을 넓히거나 지워 보세요.</span>}</div>
        )}
      </div>
    </>
  );
}

/** 누르면 그 칸으로 줄을 세우는 제목. 지금의 기준에만 순서를 알리는 화살표가 붙는다. */
function SortHead({ name, label, sort, onSort }: { name: SortKey; label: string; sort: Sort; onSort: (name: SortKey) => void }) {
  const on = sort.key === name;
  const next = on && sort.desc ? "작은 것부터" : "큰 것부터";
  return (
    <span role="columnheader" className="right" aria-sort={on ? (sort.desc ? "descending" : "ascending") : "none"}>
      <button type="button" className={classes("rank-sort", on && "on")} title={`${label} ${next} 세우기`} onClick={() => onSort(name)}>
        {label}{on && <Icon name={sort.desc ? "down" : "up"} size={14} />}
      </button>
    </span>
  );
}
const NO_ROWS: RankingRow[] = [];

/** 마우스가 표 위에 있는 동안에는 줄의 순서를 그대로 두고 값만 고친다(FE-HOME-05). */
export function useHeldOrder(rows: RankingRow[], holding: boolean, key: string): RankingRow[] {
  const held = useRef<{ key: string; rows: RankingRow[] } | null>(null);
  return useMemo(() => {
    if (holding && held.current?.key === key) {
      const fresh = new Map(rows.map((row) => [row.code, row]));
      held.current = { key, rows: held.current.rows.map((row) => fresh.get(row.code) ?? row) };
    } else {
      held.current = { key, rows };
    }
    return held.current.rows;
  }, [rows, holding, key]);
}

function Row({ row, open, onToggle }: { row: RankingRow; open: boolean; onToggle: () => void }) {
  const [ref, visible] = useVisible<HTMLDivElement>();
  const live = useLiveStock(row.code, visible);
  const merged = live ? { ...row, price: live.price, change_pct: live.change_pct, volume: live.volume, value: live.value } : row;
  return (
    <>
      <div
        ref={ref} role="row" className={classes("rank-row", open && "open")} onClick={(event) => {
          if (!(event.target as Element).closest("a,button")) onToggle();
        }}
      >
        <span role="cell"><Star code={row.code} /></span>
        <span role="cell" className="rank-name"><Link to={`/stock/${row.code}`}><StockName code={row.code} name={row.name} market={row.market} /></Link></span>
        <b role="cell" className="right">{number(merged.price)}</b>
        <b role="cell" className={classes("right", toneOf(merged.change_pct))}>{percent(merged.change_pct)}</b>
        <span role="cell" className="right">{short(merged.value)}</span>
        <span role="cell" className="right">{short(merged.volume)}</span>
        <span role="cell" className="rank-spark"><Sparkline values={row.spark} base={row.prev_close} tone={toneOf(merged.change_pct)} /></span>
        <span role="cell" className="rank-event"><Event today={row.today} /></span>
        <span role="cell"><button type="button" className={classes("rank-toggle", open && "open")} aria-expanded={open} aria-label={`${row.name} ${open ? "접기" : "펼치기"}`} onClick={onToggle}><Icon name={open ? "up" : "down"} size={18} /></button></span>
      </div>
      {open && <RowDetail code={row.code} />}
    </>
  );
}

function Event({ today }: { today: RankingRow["today"] }) {
  if (today === null) return <span className="muted">뉴스·공시를 받지 못했어요</span>;
  if (today.count === 0) return <span className="faint">오늘은 없었어요</span>;
  const more = today.count > 1 ? <span className="muted"> 외 {today.count - 1}건</span> : null;
  return (
    <>
      {today.link ? <OutLink href={today.link} className="ellipsis" title={today.title}>{today.title}</OutLink> : <span className="ellipsis" title={today.title}>{today.title}</span>}
      {more}
    </>
  );
}
