import { memo, useMemo, type UIEvent } from 'react';
import type { Epoch, Hours } from '../api/types';
import { useCandles } from '../chart';
import { hm, kst, num, pct } from '../format';
import { dirClass, Empty, ErrorBox, SkeletonRows, Table } from '../ui';
import styles from './TickList.module.css';

export interface MinuteListProps {
  symbol: string;
  /** 표의 이름. 화면 낭독기가 읽는다 */
  label: string;
  hours?: Hours;
  /** 주면 그 시각까지 끝난 봉만 보인다 */
  at?: Epoch;
}

/** 이만큼(px) 남으면 더 앞의 봉을 읽는다 */
const NEAR = 200;

/** 하루의 1분봉을 최신부터 적은 표. 체결이 없고 봉만 있을 때 체결 목록이 놓이던 자리에 둔다 */
export function MinuteList({ symbol, label, hours = 'all', at }: MinuteListProps) {
  const { bars, prevClose, loading, error, reload, loadOlder } = useCandles(symbol, '1m', { hours, at });
  const last = bars.at(-1);
  const list = useMemo(() => {
    const day = last && kst(last[0]).day;
    return bars.filter(([t]) => kst(t).day === day).reverse();
  }, [bars, last]);
  if (loading) return <Table label="1분마다의 시세를 불러오고 있어요" dense><tbody><SkeletonRows rows={5} cols={4} /></tbody></Table>;
  if (error && !last) return <ErrorBox error={error.message} onRetry={reload} />;
  if (!last) return <Empty title="아직 끝난 봉이 없어요" />;

  function onScroll({ currentTarget: box }: UIEvent<HTMLElement>) {
    const first = bars[0]!;
    if (box.scrollHeight - box.scrollTop - box.clientHeight < NEAR && kst(first[0]).day === kst(last![0]).day) loadOlder();
  }
  return (
    <div className={styles.scroll} tabIndex={0} role="group" aria-label={label} onScroll={onScroll}>
      <table aria-label={label} className={styles.list}>
        <thead>
          <tr><th scope="col">시각</th><th scope="col">가격</th><th scope="col">등락률</th><th scope="col">거래량</th></tr>
        </thead>
        <tbody>
          {list.map(([t, , , , close, volume]) => (
            <Row key={t} t={t} close={close} volume={volume} change={prevClose ? (close / prevClose - 1) * 100 : null} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 새 봉이 붙을 때 있던 줄은 다시 그리지 않는다 */
const Row = memo(function Row({ t, close, volume, change }: { t: Epoch; close: number; volume: number; change: number | null }) {
  return (
    <tr>
      <td>{hm(t)}</td>
      <td className={dirClass(change)}>{num(close)}</td>
      <td className={dirClass(change)}>{pct(change)}</td>
      <td className={styles.quantity}>{num(volume)}</td>
    </tr>
  );
});
