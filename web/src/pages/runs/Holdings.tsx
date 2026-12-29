import type { Position } from '../../api/types';
import { num, won } from '../../format';
import { averagePrice } from '../../parts/trades';
import { Change, Empty, Help, StockLink, Table, Td, Th } from '../../ui';
import styles from './Holdings.module.css';

export interface HoldingsProps {
  positions: readonly Position[];
  /** 계좌에 남은 현금 */
  cash: number;
}

/** 실행이 사서 갖고 있는 종목. 평가 금액은 지금 팔면 받을 돈이다 */
export function Holdings({ positions, cash }: HoldingsProps) {
  if (positions.length === 0) return <Empty title="갖고 있는 종목이 없어요" text={`현금 ${won(cash)}`} />;
  return (
    <Table label="보유 종목" className={styles.table}>
      <thead>
        <tr>
          <Th>종목</Th>
          <Th num>수량</Th>
          <Th num>산 가격</Th>
          <Th num>지금 가격</Th>
          <Th num><Help plain text="지금 팔면 수수료와 세금을 빼고 받는 돈이에요">평가 금액</Help></Th>
          <Th num>손익</Th>
        </tr>
      </thead>
      <tbody>
        {positions.map((p) => (
          <tr key={p.symbol}>
            <Td><StockLink stock={p} mark={0} /></Td>
            <Td num>{num(p.quantity)}주</Td>
            <Td num>{averagePrice(p.avg_price)}</Td>
            <Td num>{won(p.price)}</Td>
            <Td num>{won(p.value)}</Td>
            <Td num className={styles.pnl}><Change pct={p.pnl_pct} amount={p.pnl} /></Td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <Td>현금</Td>
          <Td num colSpan={4}>{won(cash)}</Td>
          <Td />
        </tr>
      </tfoot>
    </Table>
  );
}
