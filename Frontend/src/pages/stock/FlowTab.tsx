import { useMemo, useState } from "react";
import { TimeLines, type TimeSeries } from "@/chart/TimeLines";
import { DayPicker, useMarketDays } from "@/components/Calendar";
import { InfoTip, Problem, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { marketState, timeLabel } from "@/lib/clock";
import { number, plainPercent, shares, short } from "@/lib/format";
import { useQuery } from "@/lib/query";
import { useStore } from "@/lib/store";
import type { Flow } from "@/lib/types";

/** 누가 사고팔았는지(FE-STOCK-10). 받지 못한 값은 만들지 않고 까닭을 적는다. */
export function FlowTab({ code }: { code: string }) {
  const today = useStore(marketState)?.day;
  const known = useMarketDays().data?.days.map((item) => item.day) ?? [];
  const days = today && !known.includes(today) && known.length ? [...known, today] : known;
  const [chosen, setChosen] = useState<string | null>(null);
  const day = chosen ?? today ?? days.at(-1) ?? null;
  const query = useQuery<Flow>(day ? `/api/flow?code=${code}&day=${day}` : null, () => api.get<Flow>("/api/flow", { code, day }), { every: day === today ? 20_000 : undefined, fresh: day === today ? 5_000 : 600_000 });
  return (
    <div className="flow-tab">
      {day && <div className="flow-head"><DayPicker value={day} days={days} onChange={setChosen} label="날짜 고르기" /></div>}
      {!query.data ? (query.error ? <section className="card"><Problem error={query.error} onRetry={() => void query.reload()} /></section> : <section className="card card-pad"><Skeleton rows={6} /></section>) : <FlowCards flow={query.data} />}
    </div>
  );
}

function FlowCards({ flow }: { flow: Flow }) {
  const rows = flow.by_half_hour?.rows;
  const series = useMemo<TimeSeries[]>(() => (rows ? [
    { name: "산 체결", color: "red", bars: true, points: rows.map(([t, buy]) => [t, buy]) },
    { name: "판 체결", color: "blue", bars: true, points: rows.map(([t, , sell]) => [t, sell]) },
  ] : []), [rows]);
  const { sides, investors } = flow;
  const total = sides ? sides.buy + sides.sell + sides.unknown : 0;
  const share = (value: number) => (total > 0 ? (value / total) * 100 : 0);
  return (
    <div className="flow-cards">
      <section className="card card-pad">
        <h2>누가 사고팔았는지 <InfoTip>개인, 외국인, 기관이 산 수량에서 판 수량을 뺀 값이에요.</InfoTip></h2>
        {investors === null ? (
          <div className="empty"><strong>투자자별 매매를 받는 곳이 아직 없어요</strong><span>개인·외국인·기관의 매매를 주는 곳이 이어지면 여기에 나와요. 그때까지는 아래의 체결만 보여 드려요.</span></div>
        ) : investors.length === 0 ? <div className="empty"><strong>이날의 투자자별 매매가 없어요</strong></div> : (
          <table className="table">
            <thead><tr><th>누가</th><th className="num">산 수량</th><th className="num">판 수량</th><th className="num">차이</th></tr></thead>
            <tbody>{investors.map((row) => <tr key={row.who}><td>{row.who}</td><td className="num">{number(row.buy)}</td><td className="num">{number(row.sell)}</td><td className={`num bold ${row.net > 0 ? "up" : row.net < 0 ? "down" : ""}`}>{row.net > 0 ? "+" : ""}{number(row.net)}</td></tr>)}</tbody>
          </table>
        )}
      </section>
      <section className="card card-pad">
        <h2>산 체결과 판 체결 <InfoTip>산 체결은 나와 있는 매도 호가를 사 간 것, 판 체결은 나와 있는 매수 호가에 판 것이에요. 누가 그랬는지는 알 수 없어요.</InfoTip></h2>
        {!sides || total === 0 ? <div className="empty"><strong>이날의 체결이 없어요</strong></div> : (
          <>
            <div className="sides-bar" role="img" aria-label={`산 체결 ${plainPercent(share(sides.buy))}, 판 체결 ${plainPercent(share(sides.sell))}`}>
              <i className="up" style={{ flexGrow: sides.buy }} /><i style={{ flexGrow: sides.unknown }} /><i className="down" style={{ flexGrow: sides.sell }} />
            </div>
            <dl className="sides-numbers">
              <div><dt>산 체결</dt><dd className="up">{plainPercent(share(sides.buy))}<small>{shares(sides.buy)}</small></dd></div>
              {sides.unknown > 0 && <div><dt>모름</dt><dd>{plainPercent(share(sides.unknown))}<small>{shares(sides.unknown)}</small></dd></div>}
              <div className="right"><dt>판 체결</dt><dd className="down">{plainPercent(share(sides.sell))}<small>{shares(sides.sell)}</small></dd></div>
            </dl>
          </>
        )}
      </section>
      <section className="card card-pad flow-chart">
        <h2>30분마다</h2>
        <p className="series-names"><span><i style={{ background: "var(--up)" }} />산 체결</span><span><i style={{ background: "var(--down)" }} />판 체결</span></p>
        {!rows || rows.length === 0 ? <div className="empty"><strong>이날의 체결이 없어요</strong></div>
          : <TimeLines series={series} zero height={240} label="30분마다 산 체결과 판 체결" format={(value) => short(value)} timeText={(t) => timeLabel(t - 1800)} />}
      </section>
    </div>
  );
}
