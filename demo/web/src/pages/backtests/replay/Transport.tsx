import type { Epoch } from '../../../api/types';
import { kstEpoch } from '../../../format';
import { Button, Segmented } from '../../../ui';
import type { RunView } from '../../runs/merge';
import { DayBar } from './DayBar';
import { speedOptions } from './status';
import styles from './Transport.module.css';

export type Action = 'pause' | 'resume' | 'stop' | 'speed' | 'seek';

export interface TransportProps {
  view: RunView;
  /** 처음부터를 눌렀을 때 돌아갈 시각 */
  from: Epoch;
  /** 서버의 답을 기다리는 일 */
  busy: Action | null;
  onControl: (action: Action, value?: number) => Promise<unknown>;
}

/** 끝난 재생은 서버가 빠르기를 바꿔 주지 않는다 */
const LOCKED = speedOptions.map((o) => ({ ...o, disabled: true }));

/** 재생을 멈추고, 빠르기를 바꾸고, 하루의 다른 시각으로 옮기는 줄 */
export function Transport({ view: { run, seen }, from, busy, onControl }: TransportProps) {
  const over = run.status === 'finished';
  const paused = run.status === 'paused';
  return (
    <div className={styles.row}>
      {over ? (
        <Button
          kind="primary" icon="undo" className={styles.play}
          busy={busy === 'seek'} onClick={() => onControl('seek', from)}
        >
          다시 재생
        </Button>
      ) : (
        <Button
          kind="primary" icon={paused ? 'play' : 'pause'} className={styles.play}
          busy={busy === 'pause' || busy === 'resume'} onClick={() => onControl(paused ? 'resume' : 'pause')}
        >
          {paused ? '이어서' : '일시정지'}
        </Button>
      )}
      <DayBar
        day={run.day} clock={run.clock} orders={seen}
        onSeek={(t) => onControl('seek', Math.min(t, kstEpoch(run.day, '15:30')))}
      />
      <Segmented
        label="재생 빠르기" size="s" value={String(run.speed)} options={over ? LOCKED : speedOptions}
        onChange={(speed) => void onControl('speed', Number(speed))}
      />
      {!over && (
        <Button size="s" icon="undo" onClick={() => onControl('seek', from)}>처음부터</Button>
      )}
    </div>
  );
}
