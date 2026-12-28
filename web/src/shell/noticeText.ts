import type { Epoch } from '../api/types';
import { hms, kst, longDay } from '../format';
import type { Link } from '../state/status';

/** 화면의 숫자가 언제의 것인지. 오늘 것이 아니면 날짜를 함께 적어야 몇 분 전의 숫자로 잘못 읽지 않는다 */
const moment = (t: Epoch, now: Epoch) => (kst(t).day === kst(now).day ? hms(t) : `${longDay(kst(t).day)} ${hms(t)}`);

export interface Stopped {
  link: Link;
  /** 서버의 말을 마지막으로 들은 때 */
  heard: Epoch;
  /** 마지막 시세가 들어온 때 */
  received: Epoch | null | undefined;
  now: Epoch;
}

/** 화면의 숫자가 멈춘 까닭과 언제의 숫자인지. 멈추지 않았으면 null */
export function noticeText({ link, heard, received, now }: Stopped): string | null {
  if (link === 'lost') return `서버와 연결이 끊겼어요. 화면의 숫자는 ${moment(heard, now)}에 멈춰 있고, 다시 잇는 중이에요.`;
  if (link !== 'stale') return null;
  return `새 시세가 들어오지 않고 있어요.${received ? ` 화면의 숫자는 ${moment(received, now)}까지의 것이에요.` : ''}`;
}
