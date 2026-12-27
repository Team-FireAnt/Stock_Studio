import type { Run } from '../../api/types';
import { livePath } from '../../state/switching';

/** 하루 재생 하나를 보는 주소 */
export const replayPath = (id: number) => `/backtests/replay/${id}`;

/** 실행 하나를 보는 주소. 켰던 것은 그 전략의 실행 상황에, 재생은 하루 재생에 있다 */
export const runPath = ({ id, mode, strategy_id }: Pick<Run, 'id' | 'mode' | 'strategy_id'>) =>
  mode === 'paper' ? livePath(strategy_id, id) : replayPath(id);
