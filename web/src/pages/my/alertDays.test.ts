import { expect, it } from 'vitest';
import type { Alert } from '../../api/types';
import { kstEpoch } from '../../format';
import { byDay } from './alertDays';

const alert = (id: number, day: string, time: string) => ({ id, t: kstEpoch(day, time) }) as Alert;

it('한국 시간의 날마다 묶고 받은 순서를 지킨다', () => {
  const list = [
    alert(4, '2026-12-24', '00:00'), alert(3, '2026-12-23', '23:59'), alert(2, '2026-12-23', '09:10'), alert(1, '2026-12-21', '15:00'),
  ];
  expect(byDay(list).map((d) => [d.day, ...d.alerts.map((a) => a.id)])).toEqual([
    ['2026-12-24', 4], ['2026-12-23', 3, 2], ['2026-12-21', 1],
  ]);
  expect(byDay([])).toEqual([]);
});
