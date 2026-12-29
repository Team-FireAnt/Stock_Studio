import { describe, expect, it } from 'vitest';
import { pilesOf } from './pile';

describe('pilesOf', () => {
  const at = (x: number, y = 0) => ({ x, y });

  it('지름의 70% 넘게 겹친 점만 묶는다', () => {
    expect(pilesOf([at(0), at(3)], 10)).toEqual([[at(0), at(3)]]); // 7이 겹친다
    expect(pilesOf([at(0), at(4)], 10)).toEqual([[at(0)], [at(4)]]); // 6만 겹친다
  });

  it('가로가 같아도 세로로 떨어져 있으면 묶지 않는다', () => {
    expect(pilesOf([at(0, 0), at(0, 20)], 10)).toEqual([[at(0, 0)], [at(0, 20)]]);
  });

  it('넣은 순서를 지킨다', () => {
    expect(pilesOf([at(0), at(50), at(1)], 10)).toEqual([[at(0), at(1)], [at(50)]]);
  });
});
