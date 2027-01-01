import { useEffect, type ReactNode } from "react";
import { Link } from "@/components/link";
import { TimeLines } from "@/chart/TimeLines";
import { StockName } from "@/components/stock";
import { classes, Empty, InfoTip, Loaded } from "@/components/ui";
import { api } from "@/lib/api";
import { momentLabel, timeLabel } from "@/lib/clock";
import { number, percent, plainPercent, short, signedWon, toneOf, withUnit, won } from "@/lib/format";
import { usePaged } from "@/lib/paged";
import { useQuery } from "@/lib/query";
import { nameOf, useStocks } from "@/lib/stocks";
import type { LiveReport, LiveStrategy, StrategyOrder } from "@/lib/types";
import { AccountBadge } from "./account";
import { turnOffTrade, useLive } from "./live";
import { StrategyOrderTable, TradeTable } from "./results";
import { SilentNotice } from "./SilentNotice";
import "./strategy.css";

// 켜 둔 매매 전략의 주문, 보유, 거래, 손익(FE-MY-06). 시작 금액이 없어 수익률이 아니라 원으로 보여 준다.

const ORDERS = 50;

export function LivePanel({ empty }: { empty: ReactNode }) {
  const { on, ended, known } = useLive();
  const report = useQuery<LiveReport>("/api/live/report", () => api.get("/api/live/report"), { fresh: 3_000, every: 30_000 });
  const shown = on ?? ended;
  return (
    <div className="live-page">
      {!known ? null : on ? <NowCard live={on} /> : (
        <section className="card card-pad">
          {ended?.state === "error" && <p className="notice bad"><span><b>{ended.name}</b> 전략이 멈췄어요. {ended.ended}</span></p>}
          {empty}
        </section>
      )}
      <Loaded query={report} rows={6}>
        {(data) => (
          <>
            <ReportCard report={data} />
            {on && on.pending_orders.length > 0 && (
              <section className="card card-pad"><h2>기다리는 주문</h2><StrategyOrderTable orders={on.pending_orders} live /></section>
            )}
            {data.holdings.length > 0 && <HoldingsCard report={data} />}
            <TradesCard report={data} />
            <OrdersCard version={shown?.judged_t ?? 0} />
            {data.runs.length > 0 && <RunsCard runs={data.runs} />}
          </>
        )}
      </Loaded>
    </div>
  );
}

function NowCard({ live }: { live: LiveStrategy }) {
  useStocks(live.request.codes);
  return (
    <section className="card card-pad live-now">
      <div className="row">
        <span className={classes("lamp", live.no_data_since !== null ? "warn" : "on")} />
        <h2 className="grow ellipsis">{live.name}</h2>
        <AccountBadge long />
        <button type="button" className="button danger" onClick={() => void turnOffTrade(live)}>끄기</button>
      </div>
      <dl className="live-facts">
        <div><dt>켠 때</dt><dd>{momentLabel(live.started_t)}</dd></div>
        <div><dt>마지막으로 판단한 봉</dt><dd>{live.judged_t ? timeLabel(live.judged_t) : "아직 없어요"}</dd></div>
        <div><dt>수수료 · 세금</dt><dd>{plainPercent(live.request.fee_pct, 3)} · {plainPercent(live.request.tax_pct, 2)}</dd></div>
      </dl>
      <SilentNotice live={live} />
      <div className="live-stocks">
        {live.request.codes.map((code) => (
          <div key={code}>
            <StockName code={code} name={nameOf(code)} size={28} />
            {live.conditions.filter((condition) => condition.code === code).map((condition, index) => (
              <span key={index} className="row small-text" title={condition.text}>
                <span className={classes("lamp", condition.passed === true && "on")} />
                <code className="grow ellipsis">{condition.text}</code>
                <span className="muted">{condition.passed === null ? "값 없음" : `${withUnit(condition.left, condition.unit)} · ${withUnit(condition.right, condition.unit)}`}</span>
              </span>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

function ReportCard({ report }: { report: LiveReport }) {
  const { summary } = report;
  const unpriced = report.holdings.filter((holding) => holding.pnl === null);
  const unrealized = report.holdings.reduce((sum, holding) => sum + (holding.pnl ?? 0), 0);
  const about = unpriced.length > 0 ? `${unpriced.map((holding) => holding.name).join(", ")}의 지금 가격을 몰라요` : report.holdings.length > 0 ? `안 판 주식 ${signedWon(unrealized)} 포함` : null;
  return (
    <section className="card card-pad">
      <div className="card-head"><h2>손익</h2><InfoTip>켠 적이 있는 매매 전략이 낸 체결을 모두 더한 값이에요. 전략만의 시작 금액이 없어서 수익률은 셈하지 않아요.</InfoTip></div>
      <dl className="figures">
        <div><dt>모두 더한 손익</dt><dd className={toneOf(summary.pnl)}>{signedWon(summary.pnl)}</dd>{about && <small>{about}</small>}</div>
        <div><dt>거래 횟수</dt><dd>{number(summary.trade_count)}번</dd><small>끝난 거래 {number(summary.closed)}번</small></div>
        <div><dt>이긴 비율</dt><dd>{plainPercent(summary.win_rate_pct)}</dd>{summary.closed > 0 && <small>{summary.closed}번 가운데 {summary.wins}번</small>}</div>
        <div><dt>수수료와 세금</dt><dd>{won(summary.fees + summary.taxes)}</dd></div>
      </dl>
      {report.equity.rows.length > 1 ? (
        <TimeLines
          label="손익 곡선" height={200} base={0} format={(value) => `${value > 0 ? "+" : ""}${short(value)}원`} timeText={momentLabel}
          series={[{ name: "손익", color: (summary.pnl ?? report.equity.rows.at(-1)![1]) >= 0 ? "red" : "blue", points: report.equity.rows, area: true }]}
        />
      ) : <p className="muted small-text">체결이 나오면 여기에 손익을 그려요.</p>}
    </section>
  );
}

function HoldingsCard({ report }: { report: LiveReport }) {
  return (
    <section className="card card-pad">
      <h2>전략이 산 보유 주식</h2>
      <div className="table-scroll">
        <table className="table">
          <thead><tr><th>종목</th><th className="num">수량</th><th className="num">평균 매수가</th><th className="num">현재가</th><th className="num">평가 손익</th></tr></thead>
          <tbody>
            {report.holdings.map((holding) => (
              <tr key={holding.code}>
                <td><Link to={`/stock/${holding.code}`}><StockName code={holding.code} name={holding.name} size={28} /></Link></td>
                <td className="num">{number(holding.shares)}주</td><td className="num">{won(holding.avg_price)}</td><td className="num">{won(holding.price)}</td>
                <td className="num"><b className={toneOf(holding.pnl)}>{signedWon(holding.pnl)}</b><small className={toneOf(holding.pnl_pct)}>{percent(holding.pnl_pct)}</small></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** 아직 팔지 않은 것은 위의 보유 주식에 있다. */
function TradesCard({ report }: { report: LiveReport }) {
  const closed = report.trades.filter((trade) => trade.exit !== "open");
  return closed.length === 0 ? null : <section className="card card-pad"><h2>끝난 거래</h2><TradeTable trades={closed} live /></section>;
}

function OrdersCard({ version }: { version: number }) {
  const { items, more, busy, loadMore, query } = usePaged<StrategyOrder>("/api/live/orders", { limit: ORDERS }, ({ orders }: { orders: StrategyOrder[] }) => orders, (order) => Number(order.id));
  const { reload } = query;
  useEffect(() => {
    if (version) void reload();
  }, [version, reload]);
  return (
    <section className="card card-pad">
      <h2>낸 주문</h2>
      <Loaded query={query} rows={3}>
        {() => (items.length === 0 ? <Empty title="아직 낸 주문이 없어요">켜 둔 매매 전략이 주문을 내면 여기에 쌓이고, 전략을 꺼도 지우지 않아요.</Empty> : (
          <>
            <StrategyOrderTable orders={items} live />
            {more && <button type="button" className="button small more" disabled={busy} onClick={loadMore}>옛 주문 더 보기</button>}
          </>
        ))}
      </Loaded>
    </section>
  );
}

function RunsCard({ runs }: { runs: LiveStrategy[] }) {
  return (
    <section className="card card-pad">
      <h2>실행 기록</h2>
      <div className="table-scroll">
        <table className="table">
          <thead><tr><th>전략</th><th>켠 때</th><th>끈 때</th><th>종목</th><th>끝난 까닭</th></tr></thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.id}>
                <td>{run.name}</td><td>{momentLabel(run.started_t)}</td><td>{run.ended_t ? momentLabel(run.ended_t) : run.state === "on" ? "켜져 있음" : "–"}</td>
                <td>{run.request.codes.map(nameOf).join(", ")}</td><td className="wrap muted">{run.ended ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
