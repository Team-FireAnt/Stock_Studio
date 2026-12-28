import { describe, expect, it } from 'vitest';
import {
  canBeNegative, digitsOf, isNumber, placeOf, readNumber, readWord, toText, writeNumber, writeWord,
  type ChipKind, type NumberKind, type Place, type WordKind,
} from './chips';

const at = (section: Place['section'], into = '', negated = false): Place => ({ section, negated, into });

describe('숫자 값', () => {
  it.each<[NumberKind, string, number, string]>([
    ['ratio', '3%', 3, '3%'],
    ['ratio', '1.5%', 1.5, '1.5%'],
    ['ratio', '-0.25%', -0.25, '-0.25%'],
    ['ratio', '0%', 0, '0%'],
    ['krw', '30000KRW', 30000, '30,000원'],
    ['krw', '99999000KRW', 99_999_000, '99,999,000원'],
    ['krw', '100000000KRW', 1e8, '1억원'],
    ['krw', '-150000000KRW', -1.5e8, '-1.5억원'],
    ['krw', '123000000KRW', 1.23e8, '12,300만원'],
    ['krw', '123456789KRW', 123_456_789, '123,456,789원'],
    ['krw', '9000000000000KRW', 9e12, '90,000억원'],
    ['shares', '10shares', 10, '10주'],
    ['shares', '1500shares', 1500, '1,500주'],
    ['minutes', '10m', 10, '10분'],
    ['bars', '20', 20, '20봉'],
    ['number', '3', 3, '3'],
    ['number', '0.000001', 0.000001, '0.000001'],
    ['number', '-1.5', -1.5, '-1.5'],
  ])('%s %s', (kind, code, value, text) => {
    expect(readNumber(kind, code)).toBe(value);
    expect(toText(kind, code)).toBe(text);
    expect(writeNumber(kind, value, at('when')).source).toBe(code);
  });

  it('그 종류로 적힌 값이 아니면 읽지 않는다', () => {
    const cases: [NumberKind, string][] = [
      ['ratio', '3'], ['ratio', 'limit%'], ['ratio', '3 %'], ['krw', '30000'], ['krw', '30,000KRW'], ['shares', '10주'],
      ['shares', 'shares'], ['bars', 'bars'], ['bars', '20m'], ['number', '007'], ['number', '1.'], ['number', ''],
    ];
    for (const [kind, code] of cases) {
      expect(readNumber(kind, code), `${kind} ${code}`).toBeNull();
      expect(toText(kind, code), `${kind} ${code}`).toBeNull();
    }
  });

  it('빈 칸과 언어가 담지 못하는 큰 수는 쓰지 않는다', () => {
    expect(writeNumber('krw', null, at('buy')).problem).toMatch('숫자를');
    expect(writeNumber('krw', 9e12, at('buy')).source).toBe('9000000000000KRW');
    expect(writeNumber('krw', 9e12 + 1, at('buy')).problem).toMatch('너무 큰');
    expect(writeNumber('number', -1e13, at('when')).problem).toMatch('너무 큰');
  });

  it('0은 뜻이 있는 자리에서만 쓴다', () => {
    const sizes: [NumberKind, Place][] = [
      ['ratio', at('sell', 'take_profit')], ['ratio', at('sell', 'sell')], ['krw', at('buy', 'buy')],
      ['krw', at('guard')], ['shares', at('buy', 'buy')], ['shares', at('sell', 'sell')],
      ['minutes', at('sell', 'max_hold')], ['minutes', at('when', 'within')],
      ['number', at('buy', 'top')], ['number', at('when', 'top')],
      ['bars', at('when', 'sma')], ['bars', at('chart', 'highest')],
    ];
    for (const [kind, place] of sizes)
      expect(writeNumber(kind, 0, place).problem, `${kind} ${place.section} ${place.into}`).toMatch('0보다 큰');
    expect(writeNumber('ratio', 0, at('when')).source).toBe('0%'); // 전날보다 0% 넘게 올랐을 때
    expect(writeNumber('ratio', 0, at('sell')).source).toBe('0%'); // position(target).return_pct > 0%
    expect(writeNumber('shares', 0, at('when')).source).toBe('0shares'); // volume > 0shares
    // 신호가 난 가격보다 조금도 불리하지 않게
    for (const section of ['buy', 'sell'] as const)
      expect(writeNumber('ratio', 0, at(section, 'max_slip')).source).toBe('0%');
  });

  it('음수는 견주는 값에만 쓴다', () => {
    expect(writeNumber('ratio', -2, at('when')).source).toBe('-2%');
    expect(writeNumber('krw', -1000, at('chart')).source).toBe('-1000KRW');
    expect(writeNumber('ratio', -1, at('sell')).source).toBe('-1%');
    const others: [NumberKind, Place][] = [
      ['ratio', at('sell', 'stop_loss')], ['ratio', at('buy', 'max_slip')], ['krw', at('guard')],
      ['shares', at('when')], ['bars', at('when')], ['minutes', at('when')],
    ];
    for (const [kind, place] of others)
      expect(writeNumber(kind, -3, place).problem, `${kind} ${place.section}`).toMatch('0보다 작은');
    // -2% 의 2% 자리에 -3 을 넣으면 --3%, 곧 +3% 가 된다
    expect(writeNumber('ratio', -3, at('when', '', true)).problem).toMatch('0보다 작은');
    expect(canBeNegative('ratio', at('when', '', true))).toBe(false);
  });

  it('코드에서 값이 놓인 자리를 읽는다', () => {
    const code = `rate = 7%
on bar_close(1m) {
    if position(target).return_pct > -2% and within(up, 10m) { sell(target, 50%) }
    stop_loss( target, 1.5%, max_slip = 4%)
    buy(top(picks, 3, by=volume), 1000KRW)
}`;
    const place = (text: string) => placeOf('sell', code.slice(0, code.indexOf(text)));
    expect(place('7%')).toEqual(at('sell'));
    expect(place('2%')).toEqual(at('sell', '', true));
    expect(place('10m')).toEqual(at('sell', 'within'));
    expect(place('50%')).toEqual(at('sell', 'sell'));
    expect(place('1.5%')).toEqual(at('sell', 'stop_loss'));
    expect(place('4%')).toEqual(at('sell', 'max_slip'));
    expect(place('3, by')).toEqual(at('sell', 'top'));
    expect(place('1000KRW')).toEqual(at('sell', 'buy'));
    // 주석과 글자 안의 괄호는 코드가 아니다
    const noted = '// stop_loss( 는 아래에 있어요\nif a.change_from_prev_close_pct > 3% { alert(a, "올랐어요 :)", 5%) }';
    expect(placeOf('when', noted.slice(0, noted.indexOf('3%')))).toEqual(at('when'));
    expect(placeOf('chart', noted.slice(0, noted.indexOf('5%')))).toEqual(at('chart', 'alert'));
  });

  it('일어날 수 없는 비율과 반 토막 난 종목 수는 쓰지 않는다', () => {
    expect(writeNumber('ratio', 150, at('sell', 'stop_loss')).problem).toMatch('100%보다 작아야');
    expect(writeNumber('ratio', 100, at('sell', 'stop_loss')).problem).toMatch('100%보다 작아야');
    expect(writeNumber('ratio', 99.5, at('sell', 'stop_loss')).source).toBe('99.5%');
    expect(writeNumber('ratio', 101, at('sell', 'sell')).problem).toMatch('100%까지만');
    expect(writeNumber('ratio', 100, at('sell', 'sell')).source).toBe('100%');
    expect(writeNumber('ratio', 30.5, at('buy', 'max_slip')).problem).toMatch('30%까지만');
    expect(writeNumber('ratio', 150, at('sell', 'take_profit')).source).toBe('150%');
    expect(writeNumber('bars', 65_535, at('when', 'sma')).source).toBe('65535');
    expect(writeNumber('bars', 65_536, at('when', 'sma')).problem).toMatch('65,535봉까지만');
    expect(digitsOf('number', at('buy', 'top'))).toBe(0);
    expect(digitsOf('number', at('when'))).toBe(6);
  });
});

describe('글자 값', () => {
  it.each<[WordKind, string, string, string]>([
    ['stock', '"SK하이닉스"', 'SK하이닉스', 'SK하이닉스'],
    ['theme', '"HBM"', 'HBM', 'HBM'],
    ['time', '"09:05"', '09:05', '09:05'],
    ['color', 'yellow', 'yellow', '노란색'],
    ['text', String.raw`"\"돌파\" \\ 확인"`, String.raw`"돌파" \ 확인`, String.raw`"돌파" \ 확인`],
    ['text', String.raw`"끝에 \\"`, '끝에 \\', '끝에 \\'],
  ])('%s %s', (kind, code, word, text) => {
    expect(readWord(kind, code)).toBe(word);
    expect(toText(kind, code)).toBe(text);
    expect(writeWord(kind, word).source).toBe(code);
  });

  it('그 종류로 적힌 값이 아니면 읽지 않는다', () => {
    const cases: [WordKind, string][] = [
      ['stock', 'leader'], ['text', '"끝이 없는'], ['text', '"a"b"'], ['text', String.raw`"끝\"`], ['text', '"두\n줄"'],
      ['color', 'brown'], ['color', 'constructor'], ['color', '"red"'],
    ];
    for (const [kind, code] of cases) expect(readWord(kind, code), `${kind} ${code}`).toBeNull();
  });

  it('시각은 여러 모양으로 쳐도 한 모양으로 적고, 없는 시각은 쓰지 않는다', () => {
    const cases = [
      ['9:30', '"09:30"'], ['930', '"09:30"'], ['0930', '"09:30"'], ['14:50', '"14:50"'], ['1450', '"14:50"'],
      ['0:00', '"00:00"'], ['23:59', '"23:59"'],
    ] as const;
    for (const [typed, code] of cases) expect(writeWord('time', typed).source, typed).toBe(code);
    for (const typed of ['24:00', '14:60', '9', '9:3', '14시', '14:5a', '1 450', '12345'])
      expect(writeWord('time', typed).problem, typed).toMatch('없는 시각');
  });

  it('빈 글자는 쓰지 않고 앞뒤 빈칸은 뺀다', () => {
    expect(writeWord('text', '   ').problem).toMatch('글자를');
    expect(writeWord('time', '').problem).toMatch('시각을');
    expect(writeWord('text', '  돌파 확인 ').source).toBe('"돌파 확인"');
  });
});

it('값의 종류는 숫자나 글자 가운데 하나다', () => {
  const kinds: Record<ChipKind, boolean> = {
    ratio: true, krw: true, shares: true, minutes: true, bars: true, number: true,
    stock: false, theme: false, time: false, color: false, text: false,
  };
  for (const [kind, number] of Object.entries(kinds)) expect(isNumber(kind as ChipKind), kind).toBe(number);
});
