import { listen } from '../api/live';
import type { Indices } from '../api/types';
import { shared } from './shared';

const indices = shared<Indices>('/indices', (set) => listen('index', set));

/** 코스피와 코스닥. 수집한 종목으로 계산한 값이라 공식 지수가 아니다 */
export const useIndices = indices.use;
