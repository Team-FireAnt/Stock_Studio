import { describe, expect, it } from 'vitest';
import type { Backtest, BacktestSummary } from '../../api/types';
import { endingOf, follow, NOTHING, type Following } from './ending';

const summary = { return_pct: 1.234, trades: 8 } as BacktestSummary;
const test = (id: number, status: Backtest['status'], more: Partial<BacktestSummary> = {}) =>
  ({ id, status, error: '', result: status === 'done' ? { summary: { ...summary, ...more } } : null }) as Backtest;

/** 화면이 차례로 본 것. 주소의 번호와, 읽었으면 그 백테스트 */
const see = (...steps: [number | null, Backtest?][]) =>
  steps.reduce<Following>((now, [id, backtest]) => follow(now, id, backtest), NOTHING);

describe('끝난 것을 알릴 때', () => {
  it('도는 것을 보고 있다가 끝나면 알린다', () => {
    expect(see([5, test(5, 'running')]).ended).toBeNull();
    expect(see([5, test(5, 'running')], [5, test(5, 'done')]).ended).toBe(5);
    expect(see([5, test(5, 'running')], [5, test(5, 'failed')]).ended).toBe(5);
  });

  it('시작한 것이 첫 답에 벌써 끝나 있어도 알린다', () => {
    const started = { waiting: 5, ended: null };
    expect(follow(started, 4, test(4, 'done'))).toBe(started); // 아직 앞의 결과가 보이는 동안
    expect(follow(started, 5, test(5, 'done')).ended).toBe(5);
  });

  it('지난 결과를 열 때는 말하지 않는다', () => {
    expect(see([4, test(4, 'done')])).toBe(NOTHING);
  });

  it('다른 결과로 갔다가 돌아와도 다시 말하지 않는다', () => {
    const ended = [[5, test(5, 'running')], [5, test(5, 'done')]] as [number, Backtest][];
    expect(see(...ended, [4]).ended).toBeNull();
    expect(see(...ended, [4], [4, test(4, 'done')], [5, test(5, 'done')]).ended).toBeNull();
  });
});

it('결과를 한 문장으로 읽어 준다', () => {
  expect(endingOf(test(5, 'done'))).toBe('백테스트가 끝났어요. 수익률 +1.23%, 거래 8번');
  expect(endingOf(test(5, 'done', { trades: 0 }))).toBe('백테스트가 끝났어요. 한 번도 사지 않았어요.');
  expect(endingOf(test(5, 'failed'))).toBe('백테스트가 멈췄어요.');
});
