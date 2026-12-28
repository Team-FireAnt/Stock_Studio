import { expect, it } from 'vitest';
import { kstEpoch } from '../../format';
import { canOpen, filingTime, newsTime } from './news';

const TODAY = '2026-12-24';

it('주소 없는 것은 링크로 만들지 않는다', () => {
  expect(canOpen('')).toBe(false);
  expect(canOpen('https://n.news.naver.com/article/1')).toBe(true);
});

it('오늘 것은 날짜 대신 오늘이라고 적는다', () => {
  expect(newsTime(kstEpoch(TODAY, '09:05'), TODAY)).toBe('오늘 09:05');
  expect(newsTime(kstEpoch('2026-12-23', '15:10'), TODAY)).toBe('12월 23일 (수) 15:10');
  expect(newsTime(kstEpoch(TODAY, '09:05'), undefined)).toBe('12월 24일 (목) 09:05');
});

it('공시는 그날 받았을 때만 시각을 안다', () => {
  expect(filingTime(TODAY, kstEpoch(TODAY, '09:25'), TODAY)).toBe('오늘 09:25에 받음');
  expect(filingTime('2026-12-22', kstEpoch(TODAY, '09:25'), TODAY)).toBe('12월 22일 (화)');
});
