import { describe, expect, it } from 'vitest';
import { caretAfter, readable, stepFrom, tidy, toNumber } from './number';

const won = { digits: 0, negative: false };
const pct = { digits: 1, negative: true };

describe('치는 동안의 숫자', () => {
  it.each([
    ['1234567', '1,234,567'],
    ['1,2345', '12,345'],
    ['007', '7'],
    ['0', '0'],
    ['12a만3', '123'],
    ['-5', '5'], // 음수를 받지 않는 칸
    ['1.5', '1.'], // 정수만 받는 칸. 점이 남아 있어야 뒤의 숫자가 앞에 붙지 않는다
    ['', ''],
  ])('정수 칸 %s → %s', (typed, shown) => expect(tidy(typed, won)).toBe(shown));

  it.each([
    ['-', '-'],
    ['1.', '1.'],
    ['.5', '0.5'],
    ['-1234.56', '-1,234.5'],
    ['1.2.3', '1.2'],
    ['−3', '-3'], // 화면에서 복사한 빼기 기호
  ])('소수 칸 %s → %s', (typed, shown) => expect(tidy(typed, pct)).toBe(shown));

  it.each([
    ['1.5', won, 1],
    ['1,250.75', won, 1_250],
    ['2.', won, 2],
    ['3.14', pct, 3.1],
    ['-0.25', pct, -0.2],
  ])('%s 를 한 글자씩 치면 자릿수를 넘는 소수만 버린 값이 된다', (keys, shape, value) => {
    let shown = '';
    for (const key of keys) shown = tidy(shown + key, shape);
    expect(toNumber(shown)).toBe(value);
  });

  it('아직 숫자가 아니면 null 이다', () => {
    expect(['', '-', '1,234', '-0.5', '1.'].map(toNumber)).toEqual([null, null, 1234, -0.5, 1]);
  });
});

/** "|" 가 커서다. 친 뒤의 글자를 넣으면 쉼표를 고친 뒤의 글자와 커서를 준다 */
function typed(text: string) {
  const [before = '', after = ''] = text.split('|');
  const next = tidy(before + after, won);
  const at = caretAfter(next, tidy(before, won));
  return `${next.slice(0, at)}|${next.slice(at)}`;
}
describe('커서', () => {
  it.each([
    ['1234|', '1,234|'],
    ['12|34567', '1,2|34,567'],
    ['1,2349|,567', '12,349|,567'],
    ['|5', '|5'],
    ['1a|234', '1|,234'],
  ])('%s → %s', (now, next) => expect(typed(now)).toBe(next));
});

describe('한 칸 올리고 내리기', () => {
  const tick = (price: number) => (price < 50_000 ? 50 : 100);
  it('칸의 배수에 맞춘다', () => {
    expect(stepFrom(10_005, 1, 10, 0)).toBe(10_010);
    expect(stepFrom(10_005, -1, 10, 0)).toBe(10_000);
  });
  it('호가 단위가 바뀌는 경계', () => {
    expect(stepFrom(50_000, 1, tick, 0)).toBe(50_100);
    expect(stepFrom(50_000, -1, tick, 0)).toBe(49_950);
    expect(stepFrom(49_950, 1, tick, 0)).toBe(50_000);
  });
  it('0.1 씩 열 번 올리면 정확히 1 이다', () => {
    let v = 0;
    for (let i = 0; i < 10; i++) v = stepFrom(v, 1, 0.1, 1);
    expect(v).toBe(1);
  });
});

it.each([
  [0, '0'],
  [9_999, '9,999'],
  [10_000, '1만'],
  [12_345_678, '1,234만 5,678'],
  [300_000_000, '3억'],
  [1_050_000_000_000, '1조 500억'],
  [-20_000, '−2만'],
])('%d → %s', (v, text) => expect(readable(v)).toBe(text));
