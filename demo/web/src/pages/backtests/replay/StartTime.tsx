import { useEffect, useMemo } from 'react';
import type { BarTuple, Epoch, StockRef } from '../../../api/types';
import { useCandles } from '../../../chart';
import { hm, kstEpoch } from '../../../format';
import { dirClass, Skeleton, Slider } from '../../../ui';
import styles from './StartTime.module.css';

export interface StartTimeProps {
  /** 가격 선을 그릴 종목 */
  stock: StockRef;
  day: string;
  value: Epoch;
  onChange: (t: Epoch) => void;
}

/** 그림 안의 좌표. 가로 한 칸이 1분이다 */
const [WIDTH, HEIGHT] = [390, 100];
const HOURS = [10, 11, 12, 13, 14, 15];

/** 재생을 시작할 시각. 그날의 가격 선 바로 아래에서 고르므로, 크게 움직이기 조금 앞에서 시작하기 쉽다. */
export function StartTime({ stock, day, value, onChange }: StartTimeProps) {
  const [open, close] = [kstEpoch(day, '09:00'), kstEpoch(day, '15:30')];
  const { bars, prevClose, loading } = useCandles(stock.symbol, '1m', { at: close });
  const shown = useMemo(() => bars.filter((b) => b[0] >= open && b[0] <= close), [bars, open, close]);
  const line = useMemo(() => lineOf(shown, open, prevClose), [shown, open, prevClose]);
  // 아직 끝나지 않은 날은 지금까지만 재생할 수 있다. 그보다 뒤에서 시작하면 바로 끝나 버린다
  const last = shown.at(-1)?.[0] ?? close;
  useEffect(() => {
    if (value > last) onChange(last);
  }, [value, last]);
  const part = (t: Epoch) => `${((t - open) / (close - open)) * 100}%`;
  return (
    <div>
      <p className={styles.head}>
        시작 시각 <b>{hm(value)}</b>
      </p>
      <div className={styles.plot}>
        {!line && loading && <Skeleton height="100%" />}
        {line && (
          <svg
            role="img" aria-label={`${stock.name}의 그날 가격 선`} className={dirClass(line.change)}
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none"
          >
            <path d={`M0 ${line.zero}H${WIDTH}`} className={styles.zero} />
            <path d={line.path} className={styles.line} />
          </svg>
        )}
        {/* 고른 시각보다 앞은 바로 지나간다 */}
        <span aria-hidden className={styles.skipped} style={{ width: part(value) }} />
      </div>
      <Slider label="시작 시각" hideLabel min={open} max={close} step={60} value={value} format={hm} onChange={(t) => onChange(Math.min(t, last))} />
      <div aria-hidden className={styles.hours}>
        {HOURS.map((h) => <span key={h} style={{ left: part(kstEpoch(day, `${h}:00`)) }}>{h}시</span>)}
      </div>
    </div>
  );
}

/** 봉의 종가를 이은 선과 전일 종가의 높이. 봉이 없으면 null */
function lineOf(bars: BarTuple[], open: Epoch, prevClose: number | null) {
  if (!bars.length) return null;
  const from = prevClose ?? bars[0]![1];
  const prices = [from, ...bars.map((b) => b[4])];
  const [low, high] = [Math.min(...prices), Math.max(...prices)];
  const y = (price: number) => (high === low ? HEIGHT / 2 : 4 + ((high - price) / (high - low)) * (HEIGHT - 8));
  return {
    path: bars.map((b, i) => `${i ? 'L' : 'M'}${(b[0] - open) / 60} ${y(b[4]).toFixed(1)}`).join(''),
    zero: y(from), change: bars.at(-1)![4] - from,
  };
}
