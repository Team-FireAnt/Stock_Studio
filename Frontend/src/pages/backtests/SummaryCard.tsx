import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { Icon } from "@/components/Icon";
import { InfoTip } from "@/components/ui";
import { dayLabel, dayOf, shortDay } from "@/lib/clock";
import { number, percent, plainPercent, signedWon, toneOf, won } from "@/lib/format";
import { byName, nameOf } from "@/lib/stocks";
import type { Backtest, BacktestRequest, BacktestResult } from "@/lib/types";
import { unfilledText } from "@/strategy/results";
import { countFills, fillsOf, worstTrade } from "./curve";

export function requestLine(request: BacktestRequest, days: number | null): string {
  const [first, ...others] = byName(request.codes);
  return [
    others.length ? `${nameOf(first)} 외 ${others.length}종목` : nameOf(first), `${dayLabel(request.from)} ~ ${dayLabel(request.to)}`, days === null ? "" : `거래일 ${days}일`,
    `${won(request.cash)}으로 시작`, `수수료 ${plainPercent(request.fee_pct, 3)}`, `세금 ${plainPercent(request.tax_pct, 2)}`,
  ].filter(Boolean).join(" · ");
}

/** 결과의 요약(FE-BT-05). */
export function SummaryCard({ backtest, result, onCode, onDelete }: { backtest: Backtest; result: BacktestResult; onCode: () => void; onDelete: () => void }) {
  const navigate = useNavigate();
  const { summary, trades, orders } = result;
  const open = trades.filter((trade) => trade.exit === "open");
  const openPnl = open.reduce((sum, trade) => sum + (trade.pnl ?? 0), 0);
  const worst = worstTrade(trades);
  const { buys, sells } = countFills(fillsOf(orders));
  return (
    <section className="card card-pad summary-card" aria-label="결과 요약">
      <header>
        <div>
          <h2>{backtest.name}</h2>
          <p className="muted">{requestLine(backtest.request, summary.days)}</p>
        </div>
        <span className="row">
          <button type="button" className="button small" onClick={onCode}>돌린 코드</button>
          <button type="button" className="icon-button" aria-label="이 결과 지우기" title="이 결과 지우기" onClick={onDelete}><Icon name="trash" size={18} /></button>
        </span>
      </header>
      <dl className="big-figures">
        <Figure name="수익률" value={percent(summary.return_pct)} tone={toneOf(summary.return_pct)} />
        <Figure name="손익" tip="마지막 날의 평가 금액에서 시작 금액을 뺀 값이에요. 수수료와 세금을 뺐어요." value={signedWon(summary.pnl)} tone={toneOf(summary.pnl)} note={open.length > 0 && `안 판 종목 ${signedWon(openPnl)} 포함`} />
        <Figure name="이긴 비율" tip="끝난 거래 가운데 수수료와 세금을 빼고도 번 거래의 비율이에요." value={plainPercent(summary.win_rate_pct)} note={summary.closed > 0 ? `${number(summary.closed)}번 가운데 ${number(summary.wins)}번` : "끝난 거래가 없어요"} />
        <Figure name="최대 낙폭" tip="평가 금액이 앞선 최고 금액에서 가장 많이 내려왔을 때의 폭이에요." value={percent(summary.mdd_pct)} note={summary.mdd_t !== null && `${shortDay(dayOf(summary.mdd_t))}에 가장 많이 내렸어요`} />
      </dl>
      <div className="summary-middle">
        <div className="row">
          <h3 className="grow">거래일 {number(summary.days)}일 동안 <span className="trade-count">{number(summary.trade_count)}번</span> 거래했어요.</h3>
          {worst && worst.pnl !== null && worst.pnl < 0 && <button type="button" className="button small" onClick={() => void navigate(`/backtests/${backtest.id}/debug/${worst.no}`)}>가장 크게 잃은 거래 디버깅</button>}
        </div>
        <div className="summary-text">
          <ul>
            {summary.trade_count > 0 && <li>산 것이 <b className="up">{number(buys)}번</b>, 판 것이 <b className="down">{number(sells)}번</b>이에요.</li>}
            {summary.trade_count > 0 && <li>수수료 {won(summary.fees)}과 세금 {won(summary.taxes)}을 냈어요.</li>}
            {exitSentences(result).map((text) => <li key={text}>{text}</li>)}
            {open.length > 0 && <li>{number(open.length)}종목은 끝까지 팔지 않았어요. 마지막 종가로 셈했어요.</li>}
            {unfilledSentences(orders).map((text) => <li key={text}>{text}</li>)}
          </ul>
          <aside>
            <strong>숫자를 읽기 전에</strong>
            <p>지난 시세로 계산한 과거 기록이에요. 앞으로의 수익을 뜻하지 않아요.</p>
            <p>주문은 다음 봉의 시가에 체결돼요. 같은 1분에는 고른 종목의 순서대로 사고팔아요.</p>
            <p>지정가 주문은 지난 호가가 없어서 봉의 가격으로 체결을 가려요. 켜 둔 매매 전략은 호가로 가리므로, 같은 전략이라도 체결이 다를 수 있어요.</p>
            {result.skipped_days && result.skipped_days.length > 0 && <p>{result.skipped_days.map(shortDay).join(", ")}은 1분봉이 아직 없어서 뺐어요.</p>}
            {result.notes?.map((note) => <p key={note}>{note}</p>)}
          </aside>
        </div>
      </div>
      <dl className="small-figures">
        <Figure name="수수료와 세금" value={won(summary.fees + summary.taxes)} note={`수수료 ${number(summary.fees)} · 세금 ${number(summary.taxes)}`} />
        <Figure name="슬리피지" tip="주문을 낸 봉의 종가와 체결한 가격의 차이예요. 클수록 생각한 가격과 멀리서 체결된 거예요." value={plainPercent(summary.slippage_pct, 2)} note={summary.slippage_pct === null && "체결한 주문이 없어요"} />
        <Figure name="손익비" tip="번 돈을 잃은 돈으로 나눈 값이에요. 1보다 크면 번 돈이 더 많아요." value={number(summary.profit_factor, 2)} note={summary.profit_factor === null && "잃은 거래가 없어서 셈하지 못해요"} />
        <Figure name="번 거래 평균" value={percent(summary.avg_win_pct)} tone={toneOf(summary.avg_win_pct)} />
        <Figure name="잃은 거래 평균" value={percent(summary.avg_loss_pct)} tone={toneOf(summary.avg_loss_pct)} />
        <Figure name="막힌 매수" tip="사는 조건이 맞았지만 계좌에 돈이 모자라 사지 못한 횟수예요." value={`${number(summary.blocked)}번`} />
      </dl>
    </section>
  );
}

function Figure({ name, value, tip, tone, note }: { name: string; value: string; tip?: string; tone?: string; note?: ReactNode }) {
  return <div><dt>{name}{tip && <InfoTip>{tip}</InfoTip>}</dt><dd className={tone === "flat" ? undefined : tone}>{value}</dd>{note && <small>{note}</small>}</div>;
}

function exitSentences(result: BacktestResult): string[] {
  const count = (exit: string) => result.trades.filter((trade) => trade.exit === exit).length;
  return [
    count("stop_loss") > 0 && `손절로 ${number(count("stop_loss"))}번 팔았어요.`,
    count("take_profit") > 0 && `이익을 보고 ${number(count("take_profit"))}번 팔았어요.`,
    count("max_hold") > 0 && `들고 있을 시간이 끝나 ${number(count("max_hold"))}번 팔았어요.`,
  ].filter((text): text is string => typeof text === "string");
}

function unfilledSentences(orders: BacktestResult["orders"]): string[] {
  const reasons = new Map<string, number>();
  for (const order of orders) if (order.filled_t === null && order.unfilled) reasons.set(order.unfilled, (reasons.get(order.unfilled) ?? 0) + 1);
  return [...reasons].map(([reason, count]) => `체결되지 않은 주문이 ${number(count)}번 있어요. ${unfilledText(reason)}.`);
}
