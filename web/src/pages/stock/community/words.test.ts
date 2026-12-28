import { describe, expect, it } from 'vitest';
import { kstEpoch } from '../../../format';
import { ago, exactly, firstLetter, lengthOf, randomName } from './words';

const now = kstEpoch('2026-12-24', '10:30');

describe('ago', () => {
  it.each([
    [now + 5, '방금'],
    [now - 59, '방금'],
    [now - 60, '1분 전'],
    [now - 3_599, '59분 전'],
    [now - 3_600, '1시간 전'],
    [kstEpoch('2026-12-23', '10:31'), '23시간 전'],
    [kstEpoch('2026-12-23', '10:30'), '어제'],
    [kstEpoch('2026-12-23', '00:00'), '어제'],
    [kstEpoch('2026-12-22', '23:59'), '12월 22일'],
    [kstEpoch('2025-12-31', '23:59'), '2025년 12월 31일'],
  ])('%s → %s', (t, text) => expect(ago(t, now)).toBe(text));
});

it('정확한 때는 한국 시간으로 적는다', () => {
  expect(exactly(Date.parse('2026-12-24T00:31:00Z') / 1000)).toBe('2026년 12월 24일 (목) 09:31');
});

it('글자는 앞뒤 빈칸을 빼고 이모지를 하나로 센다', () => {
  expect(lengthOf('  개미 🐜\n')).toBe(4);
});

it('이름의 첫 글자를 반으로 자르지 않는다', () => {
  expect(firstLetter('개미482')).toBe('개');
  expect(firstLetter('🐜개미')).toBe('🐜');
  expect(firstLetter('👩‍💻')).toBe('👩‍💻');
  expect(firstLetter('')).toBe('');
});

it('처음 이름은 열두 자를 넘지 않는다', () => {
  expect(randomName()).toMatch(/^개미[1-9]\d\d$/);
});
