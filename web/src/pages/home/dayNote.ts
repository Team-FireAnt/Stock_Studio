import type { Epoch, Status } from '../../api/types';
import { hm, kst, longDay } from '../../format';
import type { Link } from '../../state/status';

/** 정규장의 마지막 체결이 찍히는 시각 */
const LAST = '15:30';

type Clock = Pick<Status, 'now' | 'day' | 'phase'>;
type Feed = { feed: Pick<Status['feed'], 'state'> };

/** 화면의 시세가 어느 날 것인지에 붙이는 한 문장. at 은 마지막 체결이 있던 시각이고, 아직 모르면 null 이다 */
export function dayNote({ now, day, phase, feed }: Clock & Feed, at: Epoch | null): string {
  if (day !== kst(now).day) return feed.state === 'ended' ? '읽는 파일의 마지막 거래일이에요' : whyBefore(phase);
  if (phase === 'regular') return '정규장이 열려 있어요';
  if (phase === 'auction') return '종가를 정하는 동시호가 시간이에요';
  if (phase === 'pre' || phase === 'nxt_pre') return '아직 정규장이 열리지 않았어요'; // 저장된 거래일이 하나도 없을 때
  if (at === null) return '오늘 정규장은 끝났어요';
  // 받다가 끊긴 날도 있어서, 마지막 체결까지 다 모았을 때만 종가라고 한다
  return `오늘 정규장은 끝났어요. ${hm(at) >= LAST ? '종가 기준이에요' : `${hm(at)}까지 모은 시세예요`}`;
}

/** 오늘 시세가 아직 없어서 지난 거래일을 보여 주는 까닭 */
function whyBefore(phase: Status['phase']): string {
  switch (phase) {
    case 'holiday':
      return '오늘은 장이 쉬는 날이라 마지막 거래일을 보여 드려요';
    case 'pre':
    case 'nxt_pre':
      return '아직 정규장이 열리기 전이라 지난 거래일을 보여 드려요';
    case 'regular':
    case 'auction':
      return '정규장이 열렸어요. 첫 체결이 들어오면 오늘 시세로 바뀌어요';
    default:
      return '오늘 모은 시세가 없어서 지난 거래일을 보여 드려요';
  }
}

/** 표가 언제의 것이고 순서가 계속 바뀌는지. 표는 정규장의 체결만 세므로, 정규장이 끝나면 시간외 체결이 들어와도 그대로다 */
export function freshness({ now, day, phase }: Clock, link: Link, at: Epoch): { text: string; moving: boolean } {
  const open = day === kst(now).day && (phase === 'regular' || phase === 'auction');
  if (!open) return { text: `${longDay(day)} ${hm(at)} 기준`, moving: false };
  if (link === 'stale' || link === 'lost') return { text: `${hm(at)}에 멈춰 있어요`, moving: false };
  return { text: `${hm(at)} 기준`, moving: phase === 'regular' && link === 'live' };
}
