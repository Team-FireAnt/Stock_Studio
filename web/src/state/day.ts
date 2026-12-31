import type { Epoch } from '../api/types';
import { kst, shortDay } from '../format';
import { useStatus } from './status';

/** 화면에 시세가 보이는 날을 부르는 말. 쉬는 날과 장이 열리기 전에는 지난 거래일의 시세가 보이므로 오늘이라고 하면 안 된다 */
export interface DayName {
  today: boolean;
  /** "오늘", "12월 24일" */
  short: string;
  /** 있던 일을 말할 때: "오늘", "12월 24일에" */
  on: string;
}

export function nameDay(day: string, now: Epoch): DayName {
  if (day === kst(now).day) return { today: true, short: '오늘', on: '오늘' };
  const short = shortDay(day);
  return { today: false, short, on: `${short}에` };
}

/** 날의 이름. 날을 주지 않으면 지금 화면에 보이는 시세의 날이다 */
export function useDayName(day?: string): DayName {
  const status = useStatus();
  return status ? nameDay(day ?? status.day, status.now) : { today: true, short: '오늘', on: '오늘' };
}

/** 고친 코드를 돌려 보는 기간을 부르는 말. 서버는 마지막 두 거래일에 돌리는데, 저장된 날이 하루뿐일 수도 있다 */
export const useLately = (): string => ((useStatus()?.days.length ?? 2) < 2 ? '저장된 하루' : '최근 이틀');

/** 한국의 진짜 오늘. 서버의 말을 듣기 전에는 undefined */
export function useToday(): string | undefined {
  const status = useStatus();
  return status && kst(status.now).day;
}
