import type { Indices } from '../api/types';
import { shared } from './shared';

/** 서버의 지수는 10초에 한 번쯤 바뀐다(#97). 그 간격으로 다시 읽는다 */
const EVERY = 10_000;

const indices = shared<Indices>('/indices', () => {
  const timer = setInterval(() => void indices.reload(), EVERY);
  return () => clearInterval(timer);
});

/** 코스피와 코스닥의 가장 최근 값 */
export const useIndices = indices.use;
