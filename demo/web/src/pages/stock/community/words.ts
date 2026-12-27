import type { Epoch } from '../../../api/types';
import { hm, kst, longDay, shortDay } from '../../../format';

const [MINUTE, HOUR, DAY] = [60, 3_600, 86_400];

/** "방금", "5분 전", "3시간 전", "어제", "12월 3일" */
export function ago(t: Epoch, now: Epoch): string {
  const passed = now - t;
  if (passed < MINUTE) return '방금';
  if (passed < HOUR) return `${Math.floor(passed / MINUTE)}분 전`;
  if (passed < DAY) return `${Math.floor(passed / HOUR)}시간 전`;
  const { day, y } = kst(t);
  if (day === kst(now - DAY).day) return '어제';
  return y === kst(now).y ? shortDay(day) : `${y}년 ${shortDay(day)}`;
}

/** "2026년 12월 24일 (목) 09:31" */
export const exactly = (t: Epoch) => `${kst(t).y}년 ${longDay(kst(t).day)} ${hm(t)}`;

/** 서버가 세는 것과 같은 글자 수. 이모지 하나가 둘로 세어지지 않는다 */
export const lengthOf = (text: string) => [...text.trim()].length;

const letters = new Intl.Segmenter('ko', { granularity: 'grapheme' });

/** 눈에 보이는 첫 글자. 여러 조각으로 된 이모지도 하나로 본다 */
export const firstLetter = (name: string) => letters.segment(name)[Symbol.iterator]().next().value?.segment ?? '';

/** 이름을 정하지 않은 사람의 이름 */
export const randomName = () => `개미${100 + Math.floor(Math.random() * 900)}`;
