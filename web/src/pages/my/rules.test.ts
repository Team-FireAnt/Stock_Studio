import { describe, expect, it } from 'vitest';
import { amount, atOnce, said, takesEffect, toneOf, type Rule } from './rules';

const rule = (id: Rule['id'], unit: Rule['unit'], value: number, used: number | null = null): Rule =>
  ({ id, unit, value, used, label: '', effect: '', pending: null });

describe('takesEffect', () => {
  it('금액과 비중은 줄이면 바로, 늘리면 다음 거래일부터다', () => {
    const buy = rule('daily_buy_limit', '원', 5_000_000);
    expect([4_999_999, 5_000_000, 5_000_001].map((v) => takesEffect(buy, v))).toEqual(['now', 'same', 'later']);
    expect(takesEffect(rule('max_weight_pct', '%', 30), 30.5)).toBe('later');
  });
  it('다시 사지 않는 시간은 늘려야 엄격하다', () => {
    const repeat = rule('repeat_window_min', '분', 10);
    expect([9, 10, 11].map((v) => takesEffect(repeat, v))).toEqual(['later', 'same', 'now']);
  });
});

describe('atOnce', () => {
  it('이미 그만큼 썼을 때만 알린다', () => {
    const loss = rule('daily_loss_limit', '원', 100_000, 40_000);
    expect(atOnce(loss, 40_000)).toContain('새로 사지 않아요');
    expect(atOnce(loss, 40_001)).toBeNull();
  });
  it('셀 수 없는 규칙에는 없다', () => {
    expect(atOnce(rule('max_order_amount', '원', 2_000_000), 1)).toBeNull();
  });
});

describe('적는 말', () => {
  it('단위에 맞춘다', () => {
    expect(amount(rule('daily_buy_limit', '원', 0), 5_000_000)).toBe('5,000,000원');
    expect(amount(rule('max_weight_pct', '%', 0), 30)).toBe('30%');
    expect(amount(rule('max_weight_pct', '%', 0), 12.5)).toBe('12.5%');
    expect(amount(rule('repeat_window_min', '분', 0), 10)).toBe('10분');
  });
  it('조사는 단위를 읽는 소리에 맞춘다', () => {
    expect(said(rule('daily_buy_limit', '원', 0), 10_000, '이/가')).toBe('10,000원이');
    expect(said(rule('max_weight_pct', '%', 0), 30, '이/가')).toBe('30%가');
    expect(said(rule('max_weight_pct', '%', 0), 30, '으로/로')).toBe('30%로');
    expect(said(rule('repeat_window_min', '분', 0), 5, '을/를')).toBe('5분을');
  });
  it('여덟 할부터 주의, 닿으면 막힘이다', () => {
    expect([79, 80, 100].map((v) => toneOf(v, 100))).toEqual([undefined, 'warn', 'bad']);
  });
});
