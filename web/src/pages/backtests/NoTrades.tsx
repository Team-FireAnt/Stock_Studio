import type { Backtest, BacktestResult } from '../../api/types';
import { num } from '../../format';
import { OrderTable } from '../../parts/OrderTable';
import { ButtonLink, Panel } from '../../ui';
import s from './NoTrades.module.css';
import { RunButton } from './RunButton';

export interface NoTradesProps {
  backtest: Backtest;
  result: BacktestResult;
  /** 최근 20거래일로 다시 돌린다. 그보다 짧게 돌렸을 때만 준다 */
  onWiden?: () => Promise<unknown>;
}

/** 한 번도 사지 않았을 때. 무엇이 맞아야 했는지와 다음에 해 볼 것 */
export function NoTrades({ backtest, result, onWiden }: NoTradesProps) {
  if (result.orders.length > 0) {
    return (
      <Panel title="내려던 주문" sub="사지 못한 까닭이 주문마다 적혀 있어요" flush>
        <OrderTable orders={result.orders} />
      </Panel>
    );
  }
  const { bars, on } = result.watch_hits;
  const hits = result.watches.map((watch) => ({ ...watch, count: on[watch.id] ?? 0 }));
  return (
    <Panel title="사려면 맞아야 했던 조건" sub={`봉 ${num(bars)}개에서 조건마다 몇 번 맞았는지 셌어요`}>
      <div className={s.body}>
        <ol className={s.watches}>
          {hits.map(({ id, text, line, count }) => (
            <li key={id}>
              <p>{text} <small>코드 {line}번째 줄</small></p>
              {count ? <span>{num(count)}번</span> : <b>한 번도 안 맞음</b>}
            </li>
          ))}
        </ol>
        <div className={s.next}>
          <p>
            {hits.some((h) => h.count === 0)
              ? '한 번도 맞지 않은 조건이 있어요. 그 조건의 숫자를 바꾸거나 빼고 다시 돌려 볼 수 있어요.'
              : '조건마다 맞은 때는 있었지만, 함께 맞아서 산 적은 없어요. 드물게 맞은 조건부터 숫자를 바꿔 볼 수 있어요.'}
            {hits.some((h) => h.per_member) && ' 종목마다 보는 조건은 한 종목이라도 맞은 봉을 셌어요.'}
          </p>
          <div>
            {backtest.strategy_id !== null && (
              <ButtonLink to={`/strategies/${backtest.strategy_id}`}>조건 고치러 가기</ButtonLink>
            )}
            {onWiden && <RunButton onRun={onWiden}>최근 20거래일로 다시 돌리기</RunButton>}
          </div>
        </div>
      </div>
    </Panel>
  );
}
