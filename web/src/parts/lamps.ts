import type { RunRow, Strategy } from '../api/types';
import { isBlank } from '../editor/cards';
import type { On } from '../state/strategies';

/** 전략을 켜기 전에 알아야 할 것. 등을 누르는 자리에 함께 둔다 */
export const PAPER_NOTE = '모의 계좌로 사고팔아요. 설정한 가격에 체결되지 않을 수 있어요. 실제 계좌는 아직 연결할 수 없어요.';

/** 등 하나. look 은 색이고(on 초록, hold 노랑, off 빨강, none 바뀌는 중), word 는 옆에 언제나 함께 두는 말이다 */
export interface Light {
  look: 'on' | 'hold' | 'off' | 'none';
  word: string;
}

/** 전략 하나의 등. busy 는 켜거나 끄는 동안의 말이다 */
export function lightOf(run: Pick<RunRow, 'status'> | undefined, busy?: string): Light {
  if (busy) return { look: 'none', word: busy };
  if (!run) return { look: 'off', word: '꺼짐' };
  return run.status === 'running' ? { look: 'on', word: '켜짐' } : { look: 'hold', word: '멈춤' };
}

/** 상단의 등. 사고팔고 있는 전략이 하나라도 있으면 초록이고, 켠 것이 모두 새로 사지 않고 있으면 노랑이다 */
export function lightOfAll(on: On): Light {
  const running = [...on.values()].filter((r) => r.status === 'running').length;
  if (running) return { look: 'on', word: `${running}개 켜짐` };
  return lightOf([...on.values()][0]);
}

/** 켤 수 없는 까닭. 켤 수 있으면 null */
export function whyOff({ source, ok, errors }: Pick<Strategy, 'source' | 'ok' | 'errors'>): string | null {
  if (isBlank(source)) return '아직 비어 있어요';
  return ok ? null : `고칠 곳 ${errors}곳`;
}

/** 켜 둔 전략이 지금 하지 않는 일이 있으면 그 말. 뒤에 붙는 자세한 말은 실행 상황에 있다. 할 말이 없으면 null */
export const shortNote = ({ status_note }: Pick<RunRow, 'status_note'>) => /^.*?[.](?= |$)/.exec(status_note)?.[0].slice(0, -1) ?? null;
