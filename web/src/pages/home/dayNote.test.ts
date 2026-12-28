import { describe, expect, it } from 'vitest';
import type { Phase, Status } from '../../api/types';
import type { Link } from '../../state/status';
import { kstEpoch } from '../../format';
import { dayNote, freshness } from './dayNote';

const note = (now: string, day: string, phase: Phase, last: string | null = null, state: Status['feed']['state'] = 'live') =>
  dayNote({ now: kstEpoch(now.slice(0, 10), now.slice(11)), day, phase, feed: { state } }, last === null ? null : kstEpoch(day, last));

describe('어느 날의 시세인지', () => {
  it('장이 끝난 뒤에는 종가까지 다 모았을 때만 종가라고 한다', () => {
    expect(note('2026-12-24 16:10', '2026-12-24', 'after', '15:30')).toContain('종가 기준');
    expect(note('2026-12-24 16:10', '2026-12-24', 'after', '14:28')).toContain('14:28까지 모은 시세');
    expect(note('2026-12-24 16:10', '2026-12-24', 'after')).toBe('오늘 정규장은 끝났어요');
    expect(note('2026-12-24 10:10', '2026-12-24', 'regular', '10:09')).toBe('정규장이 열려 있어요');
  });
  it('저장된 거래일이 없어서 오늘을 보여 줄 때, 장이 열리기 전이면 끝났다고 하지 않는다', () => {
    expect(note('2026-12-24 08:30', '2026-12-24', 'nxt_pre')).toBe('아직 정규장이 열리지 않았어요');
    expect(note('2026-12-24 07:30', '2026-12-24', 'pre')).toBe('아직 정규장이 열리지 않았어요');
  });
  it('지난 거래일을 보여 줄 때는 까닭을 적는다', () => {
    expect(note('2026-12-25 10:00', '2026-12-24', 'holiday')).toContain('쉬는 날');
    expect(note('2026-12-24 08:30', '2026-12-23', 'nxt_pre')).toContain('열리기 전');
    expect(note('2026-12-24 09:00', '2026-12-23', 'regular')).toContain('첫 체결이 들어오면');
    expect(note('2026-12-24 21:00', '2026-12-23', 'closed')).toContain('오늘 모은 시세가 없어서');
  });
});

it('파일의 시세가 다 끝났으면 언제든 더 올 것처럼 말하지 않는다', () => {
  for (const [now, phase] of [['2026-12-25 10:00', 'holiday'], ['2026-12-28 08:30', 'nxt_pre'], ['2026-12-28 10:00', 'regular']] as const) {
    expect(note(now, '2026-12-24', phase, '15:30', 'ended')).toBe('읽는 파일의 마지막 거래일이에요');
  }
  expect(note('2026-12-24 21:00', '2026-12-24', 'closed', '15:30', 'ended')).toContain('종가 기준');
});

describe('표가 언제의 것인지', () => {
  const fresh = (now: string, phase: Phase, link: Link, day = '2026-12-24', last = '15:30') =>
    freshness({ now: kstEpoch(now.slice(0, 10), now.slice(11)), day, phase }, link, kstEpoch(day, last));

  it('정규장에서 시세가 들어올 때만 순서가 바뀐다', () => {
    expect(fresh('2026-12-24 10:40', 'regular', 'live', undefined, '10:39'))
      .toEqual({ text: '10:39 기준', moving: true });
    expect(fresh('2026-12-24 15:22', 'auction', 'live', undefined, '15:19'))
      .toEqual({ text: '15:19 기준', moving: false });
  });
  it('정규장이 끝난 뒤에는 시간외 시세가 들어오든 끊기든 그날의 마지막 값이다', () => {
    for (const link of ['live', 'stale', 'closed', 'lost'] as const) {
      expect(fresh('2026-12-24 16:30', 'after', link)).toEqual({ text: '12월 24일 (목) 15:30 기준', moving: false });
    }
  });
  it('장중에 끊기면 멈췄다고 하고, 지난 거래일의 표는 멈춘 것이 아니다', () => {
    expect(fresh('2026-12-24 10:45', 'regular', 'stale', undefined, '10:39').text).toBe('10:39에 멈춰 있어요');
    expect(fresh('2026-12-24 10:45', 'regular', 'lost', undefined, '10:39').text).toBe('10:39에 멈춰 있어요');
    expect(fresh('2026-12-28 09:01', 'regular', 'stale').text).toBe('12월 24일 (목) 15:30 기준');
  });
});
