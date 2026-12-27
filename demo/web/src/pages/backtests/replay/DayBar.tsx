import { useRef, useState } from 'react';
import type { Epoch, Order } from '../../../api/types';
import { hm, kstEpoch } from '../../../format';
import { cx, Slider } from '../../../ui';
import styles from './DayBar.module.css';

export interface DayBarProps {
  day: string;
  /** 전략이 보고 있는 시각 */
  clock: Epoch;
  /** 이 화면에서 본 체결. 아직 오지 않은 시각의 것은 흐리게 찍는다 */
  orders: readonly Order[];
  /** 놓은 자리의 시각으로 옮긴다. 다 옮기면 끝나는 약속을 준다 */
  onSeek: (t: Epoch) => Promise<unknown>;
}

/** 표시에서 이만큼(px) 가까이 누르면 그 주문을 누른 것으로 본다 */
const NEAR = 7;
/** 손잡이의 반지름. 막대의 양끝에서 손잡이 가운데까지의 거리다 */
const THUMB = 9;

/** 하루 막대. 끌거나 화살표로 시각을 옮기고, 매수·매도 표시를 누르면 그 주문을 내기 바로 앞으로 간다. */
export function DayBar({ day, clock, orders, onSeek }: DayBarProps) {
  const [min, max] = [kstEpoch(day, '09:00'), kstEpoch(day, '15:30')];
  const track = useRef<HTMLDivElement>(null);
  /** 끌고 있거나 옮겨지기를 기다리는 자리. 그동안에는 시계가 가도 손잡이가 움직이지 않는다 */
  const [draft, setDraft] = useState<Epoch | null>(null);
  /** 놓았지만 아직 옮기지 않은 자리. 옮기는 사이에 화살표를 여러 번 눌러도 마지막 자리로 한 번만 더 간다 */
  const next = useRef<{ draft: Epoch; to: Epoch } | null>(null);
  const moving = useRef(false);
  const inside = (t: Epoch) => Math.min(Math.max(t, min), max);
  const part = (t: Epoch) => (inside(t) - min) / (max - min);
  const left = (t: Epoch) => `calc(${THUMB}px + (100% - ${2 * THUMB}px) * ${part(t)})`;

  async function commit(byPointer: boolean) {
    if (draft === null) return;
    const width = track.current!.clientWidth - 2 * THUMB;
    const near = byPointer && orders.find((o) => Math.abs(part(o.t) - part(draft)) * width < NEAR);
    next.current = { draft, to: near ? inside(Math.floor(near.t / 60) * 60 - 60) : draft };
    if (moving.current) return;
    moving.current = true;
    let last = next.current;
    while (next.current) {
      last = next.current;
      next.current = null;
      await onSeek(last.to);
    }
    moving.current = false;
    setDraft((now) => (now === last.draft ? null : now)); // 기다리는 사이에 또 끌고 있으면 그대로 둔다
  }

  return (
    <div className={styles.bar}>
      <span>09:00</span>
      <div ref={track} className={styles.track}>
        {orders.map((o) => (
          <svg
            key={`${o.t}${o.symbol}${o.side}`} aria-hidden viewBox="0 0 10 10" data-side={o.side}
            className={cx(styles.mark, o.t > clock && styles.later)} style={{ left: left(o.t) }}
          >
            <path d={o.side === 'buy' ? 'M5 1.5L8.75 8h-7.5z' : 'M5 8.5L1.25 2h7.5z'} />
          </svg>
        ))}
        {draft !== null && <span aria-hidden className={styles.bubble} style={{ left: left(draft) }}>{hm(draft)}</span>}
        <Slider
          label="재생 시각" hideLabel min={min} max={max} step={60} value={inside(draft ?? clock)} format={hm}
          onChange={setDraft} onPointerUp={() => commit(true)} onPointerCancel={() => setDraft(null)}
          onKeyUp={() => commit(false)}
        />
      </div>
      <span>15:30</span>
    </div>
  );
}
