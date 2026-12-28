import { expect, it } from 'vitest';
import { kstEpoch } from '../format';
import { noticeText } from './noticeText';

const at = (day: string, time: string) => kstEpoch(day, time);
const now = at('2026-12-28', '10:46');

it('오늘 멈춘 숫자는 시각만, 지난 날의 숫자는 날짜도 적는다', () => {
  const stale = { link: 'stale', heard: now, now } as const;
  expect(noticeText({ ...stale, received: at('2026-12-28', '10:44') })).toContain('화면의 숫자는 10:44:00까지의');
  expect(noticeText({ ...stale, received: at('2026-12-24', '10:44') })).toContain('화면의 숫자는 12월 24일 (목) 10:44:00까지의');
  expect(noticeText({ ...stale, received: null })).toBe('새 시세가 들어오지 않고 있어요.');
});

it('끊겼을 때는 서버의 말을 마지막으로 들은 때를 적는다', () => {
  const lost = { link: 'lost', received: at('2026-12-24', '15:30'), now } as const;
  expect(noticeText({ ...lost, heard: now - 16 })).toContain('10:45:44에 멈춰 있고');
  expect(noticeText({ ...lost, heard: at('2026-12-27', '23:10') })).toContain('12월 27일 (일) 23:10:00에 멈춰 있고');
});

it('숫자가 멈추지 않았으면 알리지 않는다', () => {
  for (const link of ['live', 'closed', 'ended', 'wait'] as const) expect(noticeText({ link, heard: 0, received: 0, now })).toBeNull();
});
