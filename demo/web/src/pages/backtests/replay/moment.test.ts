import { describe, expect, it } from 'vitest';
import type { RunEvent } from '../../../api/types';
import { momentOf } from './moment';

const event = (seq: number, t: number, kind: RunEvent['kind']) =>
  ({ seq, t, kind, symbol: 'B', text: '', level: 'info', order_id: null }) satisfies RunEvent;
const seqOf = (events: RunEvent[], clock: number, speed: number) =>
  momentOf({ events, clock, speed })?.event.seq ?? null;

describe('방금 있었던 중요한 일', () => {
  it('판단과 주문은 빼고, 체결, 거절, 헌법이 멈춘 일, 코드의 알림만 보인다', () => {
    expect(seqOf([event(1, 100, 'decision'), event(2, 100, 'order')], 101, 1)).toBeNull();
    for (const kind of ['fill', 'reject', 'halt', 'alert'] as const) {
      expect(seqOf([event(1, 100, kind), event(2, 100, 'order')], 101, 1)).toBe(1);
    }
  });

  it('화면에서 8초 동안 보이게, 배속만큼 긴 시간을 방금으로 본다', () => {
    const fill = [event(1, 1_000, 'fill')];
    expect([seqOf(fill, 1_007, 1), seqOf(fill, 1_008, 1)]).toEqual([1, null]);
    expect([seqOf(fill, 1_000 + 239, 30), seqOf(fill, 1_000 + 240, 30)]).toEqual([1, null]);
  });

  it('빠르게 재생해 한꺼번에 여러 일이 생겨도 마지막 하나만 보이고 나머지는 센다', () => {
    const many = [
      event(1, 0, 'fill'), event(2, 900, 'fill'), event(3, 901, 'decision'),
      event(4, 950, 'reject'), event(5, 990, 'fill'),
    ];
    expect(momentOf({ events: many, clock: 1_000, speed: 30 })).toEqual({ event: many[4], more: 2 });
  });
});
