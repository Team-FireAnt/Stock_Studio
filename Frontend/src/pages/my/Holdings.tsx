import { StockName } from "@/components/stock";
import { Link } from "@/components/link";
import { confirmAction, Empty, InfoTip, Loaded } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { number, percent, plainPercent, signedWon, toneOf, won } from "@/lib/format";
import { setQueryData } from "@/lib/query";
import { showToast } from "@/lib/toast";
import type { Account } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { afterOrder } from "@/stock/orders";
import { useLiveAccount } from "@/strategy/account";

/** 총 평가, 손익, 주식과 현금, 보유 표, 계좌 비중(FE-MY-01). */
export function Holdings() {
  const account = useLiveAccount();
  return (
    <Loaded query={account} rows={8}>
      {(data) => (
        <>
          <TotalCard account={data} />
          <div className="my-columns">
            <HoldingsCard account={data} />
            {data.holdings.length > 0 && <WeightsCard account={data} />}
          </div>
        </>
      )}
    </Loaded>
  );
}

async function resetAccount(): Promise<void> {
  const yes = await confirmAction({
    title: "모의 계좌를 처음으로 돌릴까요?", yes: "처음으로 돌리기", danger: true,
    body: "보유한 주식과 손익이 사라지고 시작 금액만 남아요. 기다리는 주문은 취소돼요. 지난 주문 기록은 남아요. 되돌릴 수 없어요.",
  });
  if (!yes) return;
  try {
    setQueryData<Account>(KEYS.account, await api.post<Account>("/api/account/reset"));
    showToast("모의 계좌를 처음으로 돌렸어요.", "good");
  } catch (error) {
    showToast(reasonOf(error), "bad");
  }
  afterOrder();
}

function TotalCard({ account }: { account: Account }) {
  const { total, start_cash: start, stock_value: stocks, cash, pnl } = account;
  const grown = total !== null && start !== null ? total - start : null;
  const share = total && stocks !== null ? (stocks / total) * 100 : null;
  return (
    <section className="card card-pad total-card">
      <div className="card-head">
        <h2>총 평가</h2><span className="grow" />
        {account.kind === "mock" ? <button type="button" className="button small" onClick={() => void resetAccount()}>계좌 처음으로 돌리기</button> : <Link className="button small" to="/my/connection">연결 관리</Link>}
      </div>
      <strong className="total-value">{won(total)}</strong>
      {total === null ? <p className="muted">현재가를 모르는 종목이 있어서 모두 더하지 못했어요.</p>
        : grown !== null && <p className="muted">시작 금액 {won(start)}보다 <b className={toneOf(grown)}>{signedWon(grown)} ({percent((grown / start!) * 100)})</b></p>}
      <dl className="figures">
        <div><dt>오늘 손익 <InfoTip>오늘 판 주식의 손익과, 들고 있는 주식이 전일 종가(오늘 샀으면 산 가격)에서 움직인 만큼을 더한 값이에요.</InfoTip></dt><dd className={toneOf(pnl.today)}>{signedWon(pnl.today)}</dd></div>
        <div><dt>평가 손익 <InfoTip>아직 팔지 않은 주식의 손익이에요.</InfoTip></dt><dd className={toneOf(pnl.unrealized)}>{signedWon(pnl.unrealized)}</dd></div>
        <div><dt>확정 손익 <InfoTip>이미 판 주식의 손익이에요. 수수료와 세금을 뺐어요.</InfoTip></dt><dd className={toneOf(pnl.realized)}>{signedWon(pnl.realized)}</dd></div>
        <div><dt>주문할 수 있는 돈</dt><dd>{won(account.orderable_cash)}</dd>{account.orderable_cash !== cash && <small>기다리는 주문에 {won(cash - account.orderable_cash)}</small>}</div>
      </dl>
      <div className="money-split">
        <div className="split-bar" role="img" aria-label={share === null ? "주식과 현금의 비율을 몰라요" : `주식 ${plainPercent(share)}, 현금 ${plainPercent(100 - share)}`}>{share !== null && share > 0 && <span style={{ width: `${share}%` }} />}</div>
        <span><i className="stock" /> 주식 <b>{won(stocks)}</b> <span className="muted">{plainPercent(share)}</span></span>
        <span><i /> 현금 <b>{won(cash)}</b> <span className="muted">{plainPercent(share === null ? null : 100 - share)}</span></span>
      </div>
    </section>
  );
}

function HoldingsCard({ account }: { account: Account }) {
  if (account.holdings.length === 0) {
    return <section className="card"><Empty title="보유한 종목이 없어요" icon="wallet" action={<Link className="button small" to="/">종목 둘러보기</Link>}>주문이 체결되면 여기에 나와요.</Empty></section>;
  }
  return (
    <section className="card card-pad">
      <h2>보유 종목 <small className="muted">{number(account.holdings.length)}</small></h2>
      <div className="table-scroll">
        <table className="table holdings-table">
          <thead><tr><th>종목</th><th className="num">수량</th><th className="num">평균 매수가</th><th className="num">현재가</th><th className="num">평가 금액</th><th className="num">손익</th><th><span className="visually-hidden">할 일</span></th></tr></thead>
          <tbody>
            {account.holdings.map((holding) => (
              <tr key={holding.code}>
                <td><StockName code={holding.code} name={holding.name} size={32} /></td>
                <td className="num">{number(holding.shares)}주{holding.orderable_shares !== holding.shares && <small>팔 수 있는 {number(holding.orderable_shares)}주</small>}</td>
                <td className="num">{won(holding.avg_price)}</td><td className="num">{won(holding.price)}</td><td className="num">{won(holding.value)}</td>
                <td className="num"><b className={toneOf(holding.pnl)}>{signedWon(holding.pnl)}</b><small className={toneOf(holding.pnl_pct)}>{percent(holding.pnl_pct)}</small></td>
                <td>
                  <div className="row-actions">
                    <Link className="button small" to={`/stock/${holding.code}`}>차트</Link>
                    <Link className="button small up" to={`/stock/${holding.code}?order=buy`}>매수</Link>
                    <Link className="button small down" to={`/stock/${holding.code}?order=sell&shares=${holding.shares}`}>매도</Link>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function WeightsCard({ account }: { account: Account }) {
  const cash = account.total ? (account.cash / account.total) * 100 : null;
  const rows = [...account.holdings.map((holding) => ({ name: holding.name, share: holding.weight_pct, cash: false })), { name: "현금", share: cash, cash: true }].sort((a, b) => (b.share ?? -1) - (a.share ?? -1));
  return (
    <section className="card card-pad weights-card">
      <h2>계좌 비중</h2>
      <ul>
        {rows.map((row) => (
          <li key={row.name}>
            <span className="ellipsis">{row.name}</span><b>{plainPercent(row.share)}</b>
            <span className="weight-bar"><span className={row.cash ? "cash" : undefined} style={{ width: `${row.share ?? 0}%` }} /></span>
          </li>
        ))}
      </ul>
    </section>
  );
}
