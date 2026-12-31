import { describe, expect, it } from 'vitest';
import type { GraphMoves, GraphNode, GraphPair } from '../../../api/types';
import { keywordsBetween, moveLine, pairWith, spanOf, wordId } from './coMoves';

const node = (id: string, name: string): GraphNode => ({ id, kind: 'stock', name, symbol: id, change_pct: null, t: null, link: '' });
const [center, other] = [node('000660', 'SK하이닉스'), node('110990', '디아이티')];
const pair = (hit: string[] | null, miss: string[] | null, score: number | null = 0.62): GraphPair =>
  ({ from: '110990', to: '000660', score, hit_days: hit, miss_days: miss });
const moves: GraphMoves = {
  started_on: '2026-12-01', window_days: 120, threshold: 0.3,
  pairs: [pair(['2026-06-09', '2026-11-30'], ['2026-06-15']), { ...pair(['2026-06-02'], []), from: '095610' }],
};

describe('함께 움직인 기록', () => {
  it('두 회사의 기록을 방향과 상관없이 찾는다. 없으면 아직 재지 않은 것이다', () => {
    expect(pairWith({ center: '000660', moves }, '110990')?.score).toBe(0.62);
    expect(pairWith({ center: '110990', moves }, '000660')?.score).toBe(0.62);
    expect(pairWith({ center: '000660', moves }, '005930')).toBeUndefined();
    expect(pairWith({ center: '000660', moves: null }, '110990')).toBeUndefined();
  });

  it('있었던 횟수만 말한다', () => {
    expect(moveLine(center, other, moves.pairs[0]!, 120))
      .toBe('최근 120거래일 중 SK하이닉스의 주가가 3% 이상 오른 3일 가운데 2일, 디아이티도 시장 평균보다 더 올랐어요.');
    expect(moveLine(center, other, pair([], ['2026-06-15']), 120)).toContain('1일 가운데 디아이티가 시장 평균보다 더 오른 날은 없어요.');
    expect(moveLine(center, other, pair([], []), 120)).toContain('오른 날이 없었어요.');
  });

  it('모르는 것을 없는 것처럼 말하지 않는다', () => {
    expect(moveLine(center, other, pair(null, null, null), 120)).toBe('주가 기록이 모자라서 세지 못했어요.');
  });

  it('날짜 띠의 양 끝은 모든 짝의 날로 정한다', () => {
    expect(spanOf(moves)).toEqual(['2026-06-02', '2026-11-30']);
    expect(spanOf({ ...moves, pairs: [pair(null, null, null)] })).toBeNull();
  });
});

describe('키워드', () => {
  const contract = (from: string, to: string) => ({ from, to, content: '장비', link: '', since: '2026-05-01' });
  const keywords = [
    { name: '반도체 제조장비', contracts: [contract('110990', '000660'), contract('095610', '000660')] },
    { name: 'HBM', contracts: [contract('086390', '000660')] },
    { name: '반도체 검사장비', contracts: [contract('000660', '110990')] },
  ];

  it('두 회사 사이의 계약이 든 키워드를 서버가 준 순서로 준다', () => {
    expect(keywordsBetween(keywords, '000660', '110990')).toEqual(['반도체 제조장비', '반도체 검사장비']);
    expect(keywordsBetween(keywords, '000660', '005930')).toEqual([]);
    expect(keywordsBetween(undefined, '000660', '110990')).toEqual([]);
  });

  it('키워드의 id 는 종목 코드와 겹치지 않는다', () => {
    expect(wordId('HBM')).toBe('word:HBM');
  });
});
