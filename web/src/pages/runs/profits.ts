import type { Order, Run, RunEvent } from '../../api/types';

/** 이 실행이 사서 갖고 있는 종목. 모의 계좌는 여러 전략이 함께 써서, 계좌에는 다른 전략이 산 것도 있다 */
export const holdingsOf = ({ id, account }: Pick<Run, 'id' | 'account'>) => account.positions.filter((p) => p.run_id === id);

/** 이 실행이 번 돈. 끝난 거래와 갖고 있는 종목의 손익을 더한다. 목록에 나오는 손익(RunRow.pnl)과 같은 값이다 */
export const earnedBy = (run: Pick<Run, 'id' | 'account' | 'trades'>) =>
  [...run.trades, ...holdingsOf(run)].reduce((sum, { pnl }) => sum + pnl, 0);

/**
 * 사건의 번호마다 함께 적을 손익. 주문의 손익은 나눠 판 것을 모두 더한 값이라 그 주문의 마지막 체결에만 붙인다.
 */
export function profitsOf(events: readonly RunEvent[], orders: readonly Order[]): Map<number, number> {
  const last = new Map(events.filter((e) => e.kind === 'fill').map((e) => [e.order_id, e.seq]));
  return new Map(orders.flatMap(({ id, pnl }) => (last.has(id) && pnl !== null ? [[last.get(id)!, pnl]] : [])));
}
