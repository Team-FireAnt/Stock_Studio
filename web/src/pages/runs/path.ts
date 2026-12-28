import type { Run } from '../../api/types';
import { livePath } from '../../state/switching';

/** 실행 하나를 보는 주소. 그 전략의 실행 상황에 있다 */
export const runPath = ({ id, strategy_id }: Pick<Run, 'id' | 'strategy_id'>) => livePath(strategy_id, id);
