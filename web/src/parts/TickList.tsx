import { memo, useMemo } from 'react';
import type { TradeTick } from '../api/types';
import { hms, num, pct } from '../format';
import { cx, dirClass, Empty, Help } from '../ui';
import { tickKeys } from './ticks';
import styles from './TickList.module.css';

export interface TickListProps {
  /** 최신부터 */
  ticks: readonly TradeTick[];
  /** 표의 이름. 화면 낭독기가 읽는다 */
  label?: string;
}

const SIDE = { buy: ['매수', 'up'], sell: ['매도', 'down'], unknown: ['', 'flat'] } as const;

/** 체결 목록. 놓인 상자를 채우고 안에서 스크롤된다. 매수는 파는 쪽 호가에 산 체결, 매도는 사는 쪽 호가에 판 체결이다. */
export function TickList({ ticks, label = '체결' }: TickListProps) {
  const keys = useMemo(() => tickKeys(ticks), [ticks]);
  if (ticks.length === 0) return <Empty title="아직 체결이 없어요" />;
  return (
    <div className={styles.scroll} tabIndex={0} role="group" aria-label={label}>
      <table aria-label={label} className={styles.list}>
        <thead>
          <tr>
            <th scope="col">시각</th>
            <th scope="col">가격</th>
            <th scope="col">등락률</th>
            <th scope="col">
              <Help plain text="매수는 파는 쪽 가격에 산 체결, 매도는 사는 쪽 가격에 판 체결이에요">수량</Help>
            </th>
          </tr>
        </thead>
        <tbody>
          {ticks.map((tick, i) => (
            <Row key={keys[i]} tick={tick} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 새 체결이 붙을 때 있던 줄은 다시 그리지 않는다 */
const Row = memo(function Row({ tick }: { tick: TradeTick }) {
  const [word, colour] = SIDE[tick.side];
  const change = dirClass(tick.change_pct);
  return (
    <tr>
      <td>{hms(tick.t)}</td>
      <td className={change}>{num(tick.price)}</td>
      <td className={change}>{pct(tick.change_pct)}</td>
      <td className={cx(styles.quantity, colour)}>
        <small>{word}</small>
        {num(tick.volume)}
      </td>
    </tr>
  );
});
