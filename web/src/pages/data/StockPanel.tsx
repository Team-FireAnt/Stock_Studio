import type { Pipeline } from '../../api/types';
import { num, share } from '../../format';
import { cx, Panel, StockLink, Table, Td, Th, useSort } from '../../ui';
import styles from './StockPanel.module.css';

/** 종목마다 빠지거나 두 번 온 체결. 빠진 비율이 큰 것부터 */
export function StockPanel({ worst, total }: { worst: Pipeline['worst']; total: NonNullable<Pipeline['total']> }) {
  const { sorted, th } = useSort(worst, {
    missing: (r) => r.missing, duplicates: (r) => r.duplicates, trades: (r) => r.trades,
  });
  return (
    <Panel title="종목별 확인" sub={total.missing === 0 ? '모든 종목에서 빠진 양이 없어요' : '빠진 비율이 큰 순서'} flush>
      <div className={styles.table} tabIndex={0} role="region" aria-label="종목별 확인">
        <Table dense label="종목별 확인">
          <thead>
            <tr>
              <Th>종목</Th>
              <Th num {...th('missing')}>빠진 양</Th>
              <Th num {...th('duplicates')}>두 번</Th>
              <Th num {...th('trades')}>받은 체결</Th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.symbol}>
                <Td><StockLink stock={r} mark={0} /></Td>
                <Td num className={cx(r.missing > 0 && styles.bad)}>
                  {num(r.missing)}주{r.missing > 0 && ` (${share(r.missing_pct, 2)})`}
                </Td>
                <Td num>{num(r.duplicates)}건</Td>
                <Td num>{num(r.trades)}건</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </div>
    </Panel>
  );
}
