import { describe, expect, it } from 'vitest';
import { describeFilters, isFilters, readView, sameFilters, toRange, toSearch, type View } from './view';

const read = (search: string) => readView(new URLSearchParams(search));

describe('주소와 표의 모습', () => {
  it('비어 있는 주소는 거래대금 순위다', () => {
    expect(read('')).toEqual({ sort: 'value', filters: {}, open: null });
    expect(toSearch({ sort: 'value', filters: {}, open: null })).toBe('');
  });
  it('적었다가 읽으면 그대로다', () => {
    const view: View = {
      sort: 'surge', open: '042700',
      filters: {
        market: 'KOSDAQ', theme: '반도체 소재·부품', min_change: -2.5, max_change: 0,
        min_value: 10_000_000_000, max_price: 50_000,
      },
    };
    expect(read(toSearch(view))).toEqual(view);
  });
  it('뜻이 통하지 않는 값은 서버에 보내지 않는다', () => {
    expect(read('sort=best&market=NYSE&min_change=abc&min_price=1.5&max_price=-3&min_value=1e9&theme=&x=1')).toEqual({
      sort: 'value', filters: {}, open: null,
    });
    expect(read('sort=toString&market=toString')).toEqual(read('')); // 객체에 원래 있는 이름을 아는 값으로 착각하지 않는다
  });
});

describe('저장한 조건', () => {
  it('모양이 맞는 것만 읽는다', () => {
    expect(isFilters({ market: 'KOSPI', min_change: 3 })).toBe(true);
    expect(isFilters({ min_change: 3, market: 'KOSPI' })).toBe(true);
    const wrong = [null, 'KOSPI', {}, { market: 'NYSE' }, { min_price: '많이' }, { min_price: 1.5 }, { sort: 'up' }];
    for (const bad of wrong) {
      expect(isFilters(bad), JSON.stringify(bad)).toBe(false);
    }
  });
  it('적은 순서가 달라도 같은 조건이다', () => {
    expect(sameFilters({ theme: 'HBM', min_change: 3 }, { min_change: 3, theme: 'HBM' })).toBe(true);
    expect(sameFilters({ theme: 'HBM' }, { theme: 'HBM', min_change: 0 })).toBe(false);
  });
});

describe('조건을 글로', () => {
  it('거꾸로 적은 두 값은 바로잡고, 비운 칸은 정하지 않은 것으로 둔다', () => {
    expect(toRange(5, -3)).toEqual([-3, 5]);
    expect(toRange(null, 0)).toEqual([undefined, 0]);
  });
  it('한쪽만 정한 것과 양쪽을 정한 것을 나눠 적는다', () => {
    expect(describeFilters({ min_change: 3 })).toBe('등락률 +3% 이상');
    expect(describeFilters({ max_change: -2.5 })).toBe('등락률 −2.5% 이하');
    expect(describeFilters({ min_change: 0 })).toBe('등락률 0% 이상');
    expect(describeFilters({ min_price: 10_000, max_price: 50_000 })).toBe('가격 1만원~5만원');
  });
  it('걸린 것만 정해진 순서로 잇는다', () => {
    expect(describeFilters({})).toBe('');
    expect(describeFilters({ min_value: 10_000_000_000, theme: 'HBM', market: 'KOSDAQ' }))
      .toBe('코스닥 · HBM · 거래대금 100억원 이상');
  });
});
