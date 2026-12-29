import { describe, expect, it } from 'vitest';
import type { Run } from '../../api/types';
import { kstEpoch } from '../../format';
import { metLine, pricedAt } from './words';

const at = (hhmm: string, day = '2026-12-23') => kstEpoch(day, hhmm);

describe('조건이 모두 맞은 종목', () => {
  const seen = [{ id: 'a', state: true, value: '2.1%', since: null, members: [] }];
  const line = (met: Run['met'] | undefined, status: Run['status'] = 'running', status_note = '', lights: Run['lights'] = seen) =>
    metLine({ met: met!, status, status_note, lights });

  it('신호등이 모두 켜져도 한 종목에서 다 맞지 않았으면 그렇게 말한다', () => {
    expect(line({ t: at('10:02'), names: [] })).toBe('10:02에 끝난 봉에서 조건이 모두 맞은 종목이 없어요');
    expect(line({ t: at('10:02'), names: ['한미반도체'] })).toBe('10:02에 끝난 봉에서 조건이 모두 맞은 종목: 한미반도체');
  });

  it('한 줄에 들어가게 둘까지만 적고 나머지는 센다', () => {
    const names = ['피에스케이', 'ISC', '한미반도체', '케이씨텍'];
    expect(line({ t: at('10:02'), names })).toBe('10:02에 끝난 봉에서 조건이 모두 맞은 종목: 피에스케이, ISC 외 2개');
  });

  it('시작한 뒤로 판단한 봉이 없으면 아직 주문하지 않는 까닭을 말한다', () => {
    expect(line({ t: null, names: [] })).toBe('켜기 전에 끝난 봉으로 본 값이에요. 다음 봉부터 주문해요');
    // 본 값이 없거나, 장이 열리지 않았거나 끝나서 다음 봉이 없으면 그렇게 말하지 않는다
    expect(line({ t: null, names: [] }, 'running', '', [{ ...seen[0]!, state: null }])).toBeNull();
    expect(line({ t: null, names: [] }, 'running', '장이 열리는 12월 28일 09:00부터 판단해요.')).toBeNull();
    expect(line({ t: null, names: [] }, 'finished')).toBeNull();
    expect(line({ t: null, names: [] }, 'halted')).toBeNull(); // 거래 헌법이 멈춘 전략은 주문하지 않는다
  });

  it('사지 않는 전략과, 이 값을 적기 전에 저장된 실행에는 아무 말도 하지 않는다', () => {
    expect([line(null), line(undefined)]).toEqual([null, null]);
  });
});

describe('끝난 실행의 가격이 언제 것인지', () => {
  const ended = (clock: number, status: Run['status'] = 'finished') => ({ day: '2026-12-23', clock, status });

  it('종가까지 갔으면 종가, 먼저 끝냈으면 끝낸 시각이다', () => {
    expect(pricedAt(ended(at('15:32')), at('15:30'))).toBe('15:30 종가');
    expect(pricedAt(ended(at('10:12') + 33, 'stopped'), at('10:11'))).toBe('10:12 가격');
  });

  it('장이 열리기 전에 끝냈으면 앞 거래일의 종가다', () => {
    expect(pricedAt(ended(at('09:00'), 'stopped'), at('15:30', '2026-12-22'))).toBe('전일 종가');
  });

  it('돌고 있으면 지금 가격이라 적지 않는다', () => {
    expect(pricedAt(ended(at('10:12'), 'running'), at('10:11'))).toBeNull();
    expect(pricedAt(ended(at('15:32')), undefined)).toBeNull();
  });
});
