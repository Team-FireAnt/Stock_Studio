import { describe, expect, it } from 'vitest';
import type { Profile } from '../../api/types';
import { comparedTo, dividendsFirst, inEok, pivot, pointsOf, whenOf, wonText } from './finance';

type Row = Profile['financials'][number];
const row = (period: string, account: string, amount: number | null, before: number | null = null): Row =>
  ({ period, account, amount, before, statement: '손익계산서', rcept_no: '' });

describe('보고서의 기간', () => {
  it('반기보고서의 석 달은 2분기다', () => {
    expect(whenOf('2025년 반기보고서')).toEqual({ span: 'quarter', label: '25년 2분기', order: 20252 });
    expect(whenOf('2025년 사업보고서')).toEqual({ span: 'year', label: '2025년', order: 20250 });
    expect(whenOf('2025년')).toBeNull();
  });
});

describe('기간마다의 값', () => {
  const rows = [
    row('2025년 사업보고서', '매출액', 300, 200), row('2024년 사업보고서', '매출액', 200, 150),
    row('2025년 3분기보고서', '매출액', 80, 60), row('2025년 1분기보고서', '매출액', 70, 50),
    row('2025년 사업보고서', '영업이익(손실)', -5, 10),
  ];
  it('오래된 것부터 놓고, 가장 오래된 사업보고서의 전년도까지 보여 준다', () => {
    expect(pointsOf(rows, 'sales', 'year')).toEqual([
      { label: '2023년', amount: 150, before: null }, { label: '2024년', amount: 200, before: 150 },
      { label: '2025년', amount: 300, before: 200 },
    ]);
  });
  it('분기와 한 해는 섞지 않는다', () => {
    expect(pointsOf(rows, 'sales', 'quarter').map((p) => p.label)).toEqual(['25년 1분기', '25년 3분기']);
  });
  it('모르는 값과 없는 항목은 빠진다', () => {
    expect(pointsOf([row('2025년 사업보고서', '매출액', null)], 'sales', 'year')).toEqual([]);
    expect(pointsOf(rows, 'net', 'year')).toEqual([]);
    expect(pointsOf(rows, 'profit', 'year').map((p) => p.amount)).toEqual([10, -5]);
  });
});

it('재무 금액은 조와 억으로 읽고, 표에는 억 단위로 적는다', () => {
  expect(wonText(15_555_049_000_000)).toBe('15조 5,550억원');
  expect(wonText(-33_000_000_000)).toBe('−330억원');
  expect(wonText(52_345_678)).toBe('5,235만원');
  expect([15_555_049_000_000, -33_000_000_000].map(inEok)).toEqual(['155,550', '−330']);
  expect([5_230_000_000, 0].map(inEok)).toEqual(['52.3', '0.0']);
});

it('적자가 끼면 퍼센트 대신 말로 적는다', () => {
  expect(comparedTo(200, 300)).toEqual({ pct: 50 });
  expect(comparedTo(10, -5)).toEqual({ text: '적자로 바뀌었어요' });
  expect(comparedTo(-10, 5)).toEqual({ text: '흑자로 바뀌었어요' });
  expect(comparedTo(-10, -5)).toEqual({ text: '적자가 이어졌어요' });
  expect([comparedTo(null, 5), comparedTo(0, 5)]).toEqual([null, null]);
});

it('배당은 주당 배당금부터, 나머지는 원래 순서대로 놓는다', () => {
  const items = ['(연결)주당순이익(원)', '(연결)현금배당성향(%)', '주당액면가액(원)', '주당 현금배당금(원) · 보통주'];
  expect(dividendsFirst(items.map((item) => ({ item }))).map((r) => r.item)).toEqual([
    '주당 현금배당금(원) · 보통주', '(연결)현금배당성향(%)', '(연결)주당순이익(원)', '주당액면가액(원)',
  ]);
});

describe('표로 바꾸기', () => {
  const item = (period: string, name: string, value: number) => ({ period, name, group: '손익', value });
  it('항목이 줄, 기간이 열이고 없는 칸은 null 이다', () => {
    const items = [
      item('2025년 사업보고서', '매출', 3), item('2024년 사업보고서', '매출', 2), item('2025년 사업보고서', '이익', 1),
    ];
    expect(pivot(items, 'year')).toEqual({
      columns: ['2024년', '2025년'],
      rows: [{ name: '매출', group: '손익', cells: [2, 3] }, { name: '이익', group: '손익', cells: [null, 1] }],
    });
  });
  it('최근 기간만 남긴다', () => {
    const items = [2021, 2022, 2023, 2024].map((y) => item(`${y}년 사업보고서`, '매출', y));
    expect(pivot(items, 'year', 2)).toEqual({
      columns: ['2023년', '2024년'], rows: [{ name: '매출', group: '손익', cells: [2023, 2024] }],
    });
  });
});
