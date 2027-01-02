import { useMemo, useState } from "react";
import { DiffView } from "@/alchemy/DiffView";
import { TimeLines } from "@/chart/TimeLines";
import { Empty, Loaded } from "@/components/ui";
import { api } from "@/lib/api";
import { momentLabel, shortDay } from "@/lib/clock";
import { number, percent, plainPercent, signed, signedWon, toneOf, won } from "@/lib/format";
import { useQuery } from "@/lib/query";
import { byName, nameOf, useStocks } from "@/lib/stocks";
import type { Backtest, BacktestListItem, BacktestRequest, BacktestResult, BacktestSummary } from "@/lib/types";
import { dayMarks, elapsedLabel, elapsedPoints, thin } from "./curve";

// 같은 전략의 다른 결과와 견준다(FE-BT-18).

export function CompareCard({ backtest, result, others }: { backtest: Backtest; result: BacktestResult; others: BacktestListItem[] }) {
  const [picked, setPicked] = useState<number | null>(null);
  const chosen = others.find((item) => item.id === picked) ?? others[0];
  const query = useQuery<Backtest>(chosen ? `/api/backtests/${chosen.id}` : null, () => api.get(`/api/backtests/${chosen.id}`), { fresh: 600_000 });
  return (
    <section className="card card-pad compare-card" aria-label="지난 백테스트와 비교">
      <div className="card-head">
        <h2>지난 백테스트와 비교</h2>
        {chosen && (
          <select className="select" aria-label="견줄 백테스트" value={chosen.id} onChange={(event) => setPicked(Number(event.target.value))}>
            {others.map((item) => <option key={item.id} value={item.id}>{momentLabel(item.created)} · {percent(item.result?.summary.return_pct)}</option>)}
          </select>
        )}
      </div>
      {!chosen ? <Empty title="아직 견줄 백테스트가 없어요">같은 전략을 고치거나 설정을 바꿔 한 번 더 돌리면 여기서 나란히 볼 수 있어요.</Empty> : (
        <Loaded query={query} rows={8}>{(other) => (other.result ? <Comparison now={backtest} result={result} then={other} thenResult={other.result} /> : <Empty title="견줄 결과를 읽지 못했어요" />)}</Loaded>
      )}
    </section>
  );
}

const NUMBERS: { name: string; of: (summary: BacktestSummary) => number | null; text: (value: number | null) => string; gap: (value: number) => string; tone?: boolean }[] = [
  { name: "수익률", of: (item) => item.return_pct, text: percent, gap: (value) => `${signed(value, 2)}%p`, tone: true },
  { name: "손익", of: (item) => item.pnl, text: signedWon, gap: signedWon, tone: true },
  { name: "이긴 비율", of: (item) => item.win_rate_pct, text: (value) => plainPercent(value), gap: (value) => `${signed(value, 1)}%p` },
  { name: "최대 낙폭", of: (item) => item.mdd_pct, text: percent, gap: (value) => `${signed(value, 2)}%p` },
  { name: "거래 횟수", of: (item) => item.trade_count, text: (value) => `${number(value)}번`, gap: (value) => `${signed(value)}번` },
  { name: "손익비", of: (item) => item.profit_factor, text: (value) => number(value, 2), gap: (value) => signed(value, 2) },
  { name: "수수료와 세금", of: (item) => item.fees + item.taxes, text: won, gap: signedWon },
];
const SETTINGS: { name: string; text: (request: BacktestRequest) => string }[] = [
  { name: "거래 종목", text: (request) => byName(request.codes).map(nameOf).join(", ") },
  { name: "기간", text: (request) => `${shortDay(request.from)} ~ ${shortDay(request.to)}` },
  { name: "시작 금액", text: (request) => won(request.cash) },
  { name: "수수료 · 세금", text: (request) => `${plainPercent(request.fee_pct, 3)} · ${plainPercent(request.tax_pct, 2)}` },
];

function Comparison({ now, result, then, thenResult }: { now: Backtest; result: BacktestResult; then: Backtest; thenResult: BacktestResult }) {
  useStocks(useMemo(() => [...now.request.codes, ...then.request.codes], [now, then]));
  const samePeriod = now.request.from === then.request.from && now.request.to === then.request.to;
  const series = useMemo(() => {
    const points = (item: Backtest, rows: [number, number][]): [number, number][] => (
      samePeriod ? rows.map(([t, value]): [number, number] => [t, ((value - item.request.cash) / item.request.cash) * 100]) : elapsedPoints(rows, item.request.cash)
    );
    return [
      { name: "견줄 결과", color: "gray", points: thin(points(then, thenResult.equity.rows)) },
      { name: "이 결과", color: "orange", points: thin(points(now, result.equity.rows)) },
    ];
  }, [now, then, result, thenResult, samePeriod]);
  const marks = useMemo(() => dayMarks(series[1].points, samePeriod), [series, samePeriod]);
  const sameCode = now.request.source === then.request.source;
  return (
    <div className="comparison">
      <div className="table-scroll">
        <table className="table">
          <thead><tr><th><span className="visually-hidden">항목</span></th><th className="num">이 결과</th><th className="num">견줄 결과</th><th className="num">차이</th></tr></thead>
          <tbody>
            {NUMBERS.map((row) => {
              const left = row.of(result.summary);
              const right = row.of(thenResult.summary);
              return (
                <tr key={row.name}>
                  <td className="muted">{row.name}</td>
                  <td className={`num ${row.tone ? toneOf(left) : ""}`}>{row.text(left)}</td>
                  <td className={`num ${row.tone ? toneOf(right) : ""}`}>{row.text(right)}</td>
                  <td className="num muted">{left === null || right === null ? "–" : left === right ? "같음" : row.gap(left - right)}</td>
                </tr>
              );
            })}
            {SETTINGS.map((row) => {
              const left = row.text(now.request);
              const right = row.text(then.request);
              return <tr key={row.name}><td className="muted">{row.name}</td><td className="num wrap">{left}</td><td className="num wrap">{right}</td><td className="num muted">{left === right ? "같음" : <b className="changed">다름</b>}</td></tr>;
            })}
          </tbody>
        </table>
      </div>
      <h3>자산 곡선 <small className="muted">{samePeriod ? "시작한 때와 견준 수익률" : "기간이 달라서 시작한 날부터 며칠째인지로 맞췄어요"}</small></h3>
      <ul className="curve-legend"><li><i className="line orange" /> 이 결과</li><li><i className="line gray" /> 견줄 결과</li></ul>
      <TimeLines label="두 결과의 자산 곡선" height={220} base={0} format={(value) => percent(value)} timeText={samePeriod ? momentLabel : elapsedLabel} series={series} packed marks={marks} />
      <h3>코드</h3>
      {sameCode ? <p className="muted">두 결과를 낸 코드가 같아요.</p> : <DiffView before={then.request.source} after={now.request.source} label="견줄 결과의 코드에서 이 결과의 코드로 바뀐 줄" />}
    </div>
  );
}
