import type { Epoch } from '../../api/types';
import { hm, kst, longDay } from '../../format';

/** 원문을 열 수 있는지. 주소를 모르는 것은 빈 글로 온다 */
export const canOpen = (link: string) => link !== '';

/** "오늘", "12월 23일 (수)" */
const dayName = (day: string, today: string | undefined) => (day === today ? '오늘' : longDay(day));

/** 뉴스가 나온 때 */
export const newsTime = (t: Epoch, today: string | undefined) => `${dayName(kst(t).day, today)} ${hm(t)}`;

/** 공시를 낸 때. DART 목록에는 날짜만 있어서, 그날 바로 받은 것만 받은 시각을 덧붙인다 */
export const filingTime = (day: string, received: Epoch, today: string | undefined) =>
  dayName(day, today) + (kst(received).day === day ? ` ${hm(received)}에 받음` : '');
