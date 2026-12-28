import type { Flow, StockDetail } from '../../api/types';
import { share } from '../../format';
import { Missing } from '../../parts/Missing';
import { useHas } from '../../state/status';
import { Loaded, Panel, Skeleton } from '../../ui';
import { strengthOf } from './flow';
import { StrengthChart } from './StrengthChart';
import styles from './StrengthPanel.module.css';
import { useFlow } from './useFlow';

/** 차트·주문 탭에 놓는 체결강도 */
export function StrengthPanel({ stock }: { stock: StockDetail }) {
  const flow = useFlow(stock.symbol);
  const known = useHas('trades');
  return (
    <Panel flush title="체결강도" sub="정규장" className={styles.panel}>
      {known ? (
        <Loaded from={flow} skeleton={<Skeleton height="100%" />}>
          {(f) => <Strength flow={f} stock={stock} />}
        </Loaded>
      ) : <Missing what="체결" />}
    </Panel>
  );
}

/** 지금의 체결강도와 하루 동안의 흐름 */
export function Strength({ flow, stock }: { flow: Flow; stock: StockDetail }) {
  const strength = strengthOf(flow, stock);
  return (
    <div className={styles.strength}>
      <p className={styles.big}>
        <strong>{share(strength)}</strong>
        <span>{balance(strength)}</span>
      </p>
      <StrengthChart day={flow.day} points={flow.strength} />
    </div>
  );
}

const balance = (strength: number | null) => {
  if (strength === null) return '정규장 체결이 없어요';
  if (strength === 100) return '산 체결과 판 체결이 같았어요';
  return strength > 100 ? '산 체결이 더 많았어요' : '판 체결이 더 많았어요';
};
