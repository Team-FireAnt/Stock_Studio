import { describe, expect, it } from 'vitest';
import type { TeamCandle } from './candles';
import { byCode } from './liveCandles';

const candle = (code: string, minute: number, price: number): TeamCandle => ({
  code, time: `2026-12-29T10:${String(minute).padStart(2, '0')}:00+09:00`, bar_close_time: `2026-12-29T10:${String(minute + 1).padStart(2, '0')}:00+09:00`,
  session: 'regular', open: price, high: price, low: price, close: price, volume: 10,
} as TeamCandle);

describe('실시간으로 받은 말을 종목별로 나누기', () => {
  it('여러 종목의 봉이 한 묶음에 섞여 와도 종목마다 제 봉만 받는다', () => {
    const mixed = [candle('000660', 0, 1_157_000), candle('005930', 0, 181_100), candle('000660', 1, 1_158_000), candle('005930', 1, 181_200)];
    const parts = byCode({ type: 'history', candles: mixed });
    expect(parts.map(([code]) => code)).toEqual(['000660', '005930']);
    for (const [code, part] of parts) {
      expect(part.type).toBe('history');
      if (part.type === 'history') expect(part.candles.every((c) => c.code === code)).toBe(true);
    }
    expect(parts.flatMap(([, part]) => (part.type === 'history' ? part.candles : []))).toHaveLength(4);
  });

  it('한 종목의 묶음은 순서 그대로 넘긴다', () => {
    const candles = [candle('000660', 0, 1), candle('000660', 1, 2)];
    expect(byCode({ type: 'history', candles })).toEqual([['000660', { type: 'history', candles }]]);
  });

  it('봉 하나는 그 종목에, 오류는 종목 없이 넘긴다', () => {
    const one = { type: 'candle', candle: candle('005930', 3, 181_000) } as const;
    expect(byCode(one)).toEqual([['005930', one]]);
    expect(byCode({ type: 'forming', candle: one.candle, book: null })[0]![0]).toBe('005930');
    expect(byCode({ type: 'error', message: '종목이 너무 많아요' })).toEqual([[undefined, { type: 'error', message: '종목이 너무 많아요' }]]);
  });
});
