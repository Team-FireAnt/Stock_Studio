import { useMemo, useState } from 'react';
import type { RunRequest, Status, StockRef } from '../../../api/types';
import { hm, kstEpoch, longDay, pct } from '../../../format';
import { useHas } from '../../../state/status';
import { Button, dirClass, ErrorBox, NumberField, Segmented, Skeleton } from '../../../ui';
import { FLOW_EVERY, useFlow } from '../../stock/useFlow';
import { DayPicker } from './DayPicker';
import { lastWholeDay, movesOf } from './days';
import styles from './Form.module.css';
import { StartTime } from './StartTime';
import { speedOptions } from './status';

export interface ReplayFormProps {
  status: Status;
  /** 날마다의 등락을 보여 줄 종목. 전략이 조건을 보는 종목이다 */
  stock: StockRef;
  busy: boolean;
  onStart: (how: Pick<RunRequest, 'day' | 'start' | 'speed' | 'cash'>) => void;
}

const CASH = { initial: 10_000_000, min: 100_000, max: 10_000_000_000 }; // 서버가 받는 범위(engine/service.py)

/** 어느 하루를, 몇 시부터, 얼마나 빠르게, 얼마를 갖고 재생할지 */
export function ReplayForm({ status, stock, busy, onStart }: ReplayFormProps) {
  const [day, setDay] = useState(() => lastWholeDay(status.days, status.now) ?? status.day);
  const [time, setTime] = useState('09:00');
  const [speed, setSpeed] = useState('30');
  const [cash, setCash] = useState<number | null>(CASH.initial);
  const known = useHas('book');
  const flow = useFlow(stock.symbol);
  const moves = useMemo(() => flow.data && movesOf(status.days, flow.data.daily), [status.days, flow.data]);
  const chosen = moves?.find((m) => m.day === day);
  /** 아직 정규장이 끝나지 않은 날. 마지막 가격이 종가가 아니다. 끝난 뒤에도 다시 읽어 종가가 올 때까지는 여기에 든다 */
  const running = status.now < kstEpoch(status.day, '15:31') + FLOW_EVERY / 1000 ? status.day : null;
  return (
    <form
      className={styles.form}
      onSubmit={(e) => {
        e.preventDefault();
        onStart({ day, start: time, speed: Number(speed), cash: cash ?? CASH.initial });
      }}
    >
      <section>
        <header className={styles.head}>
          <h3>{longDay(day)}</h3>
          <p>
            {stock.name} {day === running ? '지금' : '종가'} <b className={dirClass(chosen?.change)}>{pct(chosen?.change)}</b> · 장중 최고{' '}
            <b className={dirClass(chosen?.high)}>{pct(chosen?.high)}</b>
          </p>
        </header>
        {moves ? (
          <DayPicker moves={moves} running={running} value={day} onChange={setDay} />
        ) : flow.error ? (
          <ErrorBox error={flow.error} onRetry={flow.reload} />
        ) : (
          <Skeleton height={122} />
        )}
      </section>
      <StartTime stock={stock} day={day} value={kstEpoch(day, time)} onChange={(t) => setTime(hm(t))} />
      <div className={styles.fields}>
        <div>
          <p className={styles.label}>빠르기</p>
          <Segmented label="빠르기" value={speed} onChange={setSpeed} options={speedOptions} />
        </div>
        <NumberField
          label="시작 금액" value={cash} onChange={setCash} onBlur={() => setCash((v) => v ?? CASH.initial)}
          min={CASH.min} max={CASH.max} step={1_000_000} unit="원" className={styles.cash}
        />
        <Button type="submit" kind="primary" icon="play" busy={busy} className={styles.go}>재생 시작</Button>
        <p>
          실제 돈은 쓰지 않아요. {known ? '그때의 호가로 체결을 흉내 내서' : '호가가 없어서 직전 가격보다 한 호가 불리하게 셈하고'}, 실제로는
          설정한 가격에 체결되지 않을 수 있어요.
        </p>
      </div>
    </form>
  );
}
