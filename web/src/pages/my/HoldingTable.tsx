import { Link } from 'react-router';
import type { Epoch, Position } from '../../api/types';
import { hm, kst, mdhm, num, pct, signedWon, won } from '../../format';
import { averagePrice } from '../../parts/trades';
import { useStatus } from '../../state/status';
import { strategies, useOn } from '../../state/strategies';
import { Button, cx, dirClass, Price, StockLink, Table, Td, Th, useFlash, useSort } from '../../ui';
import styles from './HoldingTable.module.css';

export interface HoldingTableProps {
  positions: readonly Position[];
  onSell: (symbol: string) => void;
}

/** 보유 종목. 같은 종목이라도 산 전략이 다르면 줄이 다르다 */
export function HoldingTable({ positions, onSell }: HoldingTableProps) {
  const known = strategies.use().data !== undefined;
  const on = new Set([...useOn().values()].map((r) => r.id));
  const { sorted, th } = useSort(positions, { value: (p) => p.value, pnl: (p) => p.pnl_pct });
  return (
    <Table label="보유 종목" className={styles.table}>
      <thead>
        <tr>
          <Th>종목</Th>
          <Th num>현재가</Th>
          <Th num {...th('value')}>평가 금액</Th>
          <Th num {...th('pnl')}>평가 손익</Th>
          <Th className={styles.from}>산 방법</Th>
          <Th aria-label="매도" />
        </tr>
      </thead>
      <tbody>
        {sorted.map((p) => (
          <Row
            key={`${p.symbol} ${p.run_id}`} position={p} onSell={onSell}
            left={known && p.run_id !== null && !on.has(p.run_id)}
          />
        ))}
      </tbody>
    </Table>
  );
}

interface RowProps {
  position: Position;
  /** 산 전략을 껐는지. 꺼진 전략은 갖고 있는 종목의 익절과 손절도 지키지 않는다 */
  left: boolean;
  onSell: (symbol: string) => void;
}
function Row({ position: p, left, onSell }: RowProps) {
  const price = useFlash<HTMLTableCellElement>(p.price);
  return (
    <tr>
      <Td>
        <StockLink stock={p} sub={`${num(p.quantity)}주`} />
      </Td>
      <Td num ref={price}>
        <Price value={p.price} unit />
        <span className={styles.second}>평균 {averagePrice(p.avg_price)}</span>
      </Td>
      <Td num className={styles.value}>{won(p.value)}</Td>
      <Td num className={cx(styles.gain, dirClass(p.pnl))}>
        {signedWon(p.pnl)}
        <span className={styles.second}>{pct(p.pnl_pct)}</span>
      </Td>
      <Td className={styles.from}>
        {p.run_id === null ? p.run_name : <Link to={`/runs/${p.run_id}`}>{p.run_name}</Link>}
        <span className={cx(styles.second, left && styles.left)}>
          {left ? '꺼진 전략이라 익절·손절을 지키지 않아요' : <Since t={p.opened_at} />}
        </span>
      </Td>
      <Td num>
        <Button size="s" aria-label={`${p.name} 매도`} onClick={() => onSell(p.symbol)}>매도</Button>
      </Td>
    </tr>
  );
}

function Since({ t }: { t: Epoch }) {
  const now = useStatus()?.now;
  return `${now !== undefined && kst(t).day === kst(now).day ? `오늘 ${hm(t)}` : mdhm(t)}에 샀어요`;
}
