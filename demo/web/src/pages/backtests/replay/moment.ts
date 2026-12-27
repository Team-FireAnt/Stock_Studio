import type { Run, RunEvent } from '../../../api/types';

/** 사고팔았거나, 막혔거나, 코드가 알려 달라고 한 일. 판단과 주문까지 알리면 너무 잦아서 목록에만 남긴다 */
const MATTERS: ReadonlySet<RunEvent['kind']> = new Set(['fill', 'reject', 'halt', 'alert']);
/** 화면에서 이만큼(초) 보인다 */
const SHOWN_S = 8;

export interface Moment {
  event: RunEvent;
  /** 같은 동안에 있었던 다른 중요한 일의 수. 빠르게 재생하면 여러 일이 한꺼번에 온다 */
  more: number;
}

/**
 * 방금 있었던 중요한 일 하나. 전략의 시계로 재므로 재생이 빠르면 그만큼 오래전 일까지 방금이고, 멈춰 두면 그대로 남는다.
 */
export function momentOf({ events, clock, speed }: Pick<Run, 'events' | 'clock' | 'speed'>): Moment | null {
  const lately = events.filter((e) => MATTERS.has(e.kind) && clock - e.t < SHOWN_S * speed);
  const event = lately.at(-1);
  return event ? { event, more: lately.length - 1 } : null;
}
