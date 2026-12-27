import type { Run } from '../../../api/types';

export const STATUS: Record<Run['status'], string> = {
  running: '재생 중', paused: '일시정지', stopped: '끝남', finished: '끝남', halted: '거래 헌법이 멈춤',
};

/** 상태 표시의 색 */
export const TONE = {
  running: 'on', paused: undefined, stopped: undefined, finished: undefined, halted: 'bad',
} as const;

/** 서버가 받는 배속(engine/replay.py) */
const SPEEDS = [1, 10, 30, 60, 300] as const;
export const speedOptions = SPEEDS.map((s) => ({ value: String(s), label: `${s}배` }));
