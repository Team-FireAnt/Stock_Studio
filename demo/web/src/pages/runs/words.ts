import type { Epoch, Run } from '../../api/types';
import { hm, kstEpoch } from '../../format';

/** 더 움직이지 않는 실행. 끝까지 간 재생은 되감을 수 있고, 멈춘 실행은 새로 시작해야 한다 */
export const isOver = ({ status }: Pick<Run, 'status'>) => status === 'stopped' || status === 'finished';

/** 한 줄에 적는 종목 이름의 수 */
const NAMED = 2;

/**
 * 마지막으로 판단한 봉에서 조건이 모두 맞은 종목. 신호등은 조건마다 어느 종목에서든 맞으면 켜져서, 모두 켜져 있어도
 * 주문이 나오지 않을 수 있다. 할 말이 없으면 null
 */
export function metLine({ met, status, status_note, lights }: Pick<Run, 'met' | 'status' | 'status_note' | 'lights'>): string | null {
  if (!met) return null; // 사지 않는 전략이거나, 이 값을 적기 전에 저장된 실행이다
  const { t, names } = met;
  if (t === null) {
    // 상태에 붙은 말이 있으면 장이 열리지 않았거나 끝나서 다음 봉이 없는 때다. 본 값이 없으면 할 말도 없다
    const seen = lights.some((l) => l.state !== null);
    return status === 'running' && !status_note && seen ? '켜기 전에 끝난 봉으로 본 값이에요. 다음 봉부터 주문해요' : null;
  }
  if (!names.length) return `${hm(t)}에 끝난 봉에서 조건이 모두 맞은 종목이 없어요`;
  const more = names.length - NAMED;
  return `${hm(t)}에 끝난 봉에서 조건이 모두 맞은 종목: ${names.slice(0, NAMED).join(', ')}${more > 0 ? ` 외 ${more}개` : ''}`;
}

/** 끝난 실행의 차트 머리에 있는 가격이 언제 것인지. last 는 마지막 봉이 시작한 시각이다 */
export function pricedAt(run: Pick<Run, 'day' | 'clock' | 'status'>, last: Epoch | undefined): string | null {
  if (last === undefined || !isOver(run)) return null;
  if (last < kstEpoch(run.day, '09:00')) return '전일 종가';
  return last >= kstEpoch(run.day, '15:30') ? '15:30 종가' : `${hm(run.clock)} 가격`;
}
