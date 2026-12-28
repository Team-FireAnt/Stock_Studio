import { num } from '../format';

/** 숫자 입력 칸이 쓰는 규칙. 화면과 떼어 놓아 따로 시험한다. */

export interface NumberShape {
  /** 소수점 아래 자릿수 */
  digits: number;
  negative: boolean;
}

const KEEP = /[\d.-]/;

/**
 * 친 글자에서 숫자만 남기고 쉼표를 넣는다. "1a2345" → "12,345", "007" → "7"
 * 아직 다 치지 않은 "-" 와 "1." 은 그대로 둔다. 자릿수를 넘는 소수는 버린다. 정수만 받는 칸에서도 점은 남긴다.
 * 점을 지우면 "1.5" 를 치는 사람의 5 가 앞의 1 에 붙어 열 배가 넘는 15 가 된다.
 */
export function tidy(text: string, { digits, negative }: NumberShape): string {
  const minus = negative && /^\s*[-−]/.test(text) ? '-' : '';
  const [head = '', ...tail] = text.replace(/[^\d.]/g, '').split('.');
  const whole = head.replace(/^0+(?=\d)/, '');
  const point = tail.length > 0 ? `.${tail.join('').slice(0, digits)}` : '';
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ',');
  return minus + (grouped || (point ? '0' : '')) + point;
}

/** tidy 를 거친 글자를 숫자로. 아직 숫자가 아니면 null */
export function toNumber(text: string): number | null {
  const plain = text.replaceAll(',', '');
  return /\d/.test(plain) ? Number(plain) : null;
}

/** 쉼표가 늘거나 줄어도 커서가 치던 숫자 바로 뒤에 있게 한다. before 는 고치기 전 글자에서 커서 앞부분을 tidy 한 것 */
export function caretAfter(text: string, before: string): number {
  let left = [...before].filter((c) => KEEP.test(c)).length;
  let at = 0;
  while (left > 0 && at < text.length) if (KEEP.test(text[at++]!)) left -= 1;
  return at;
}

export const clamp = (v: number, min = -Infinity, max = Infinity) => Math.max(min, Math.min(v, max));

/** 0.1 + 0.2 같은 계산 뒤에 남는 찌꺼기를 없앤다 */
export const round = (v: number, digits: number) => Number(v.toFixed(digits));

/**
 * 한 칸 올리거나 내린 값. 언제나 칸의 배수에 맞춘다. 10,005 에서 10원 칸을 올리면 10,015 가 아니라 10,010 이다.
 * 내릴 때는 바로 아래 값의 칸을 쓴다. 호가 단위가 바뀌는 경계에서 아래쪽 단위로 내려가야 하기 때문이다.
 */
export function stepFrom(
  value: number,
  dir: 1 | -1,
  step: number | ((value: number) => number),
  digits: number,
): number {
  const size = typeof step === 'number' ? step : step(dir < 0 ? value - 10 ** -digits : value);
  const at = round(value / size, 6);
  return round((dir > 0 ? Math.floor(at) + 1 : Math.ceil(at) - 1) * size, digits);
}

const UNITS = [[1e12, '조'], [1e8, '억'], [1e4, '만']] as const;

/** 큰 금액을 읽기 쉽게, 줄이지 않고 적는다. 12345678 → "1,234만 5,678" */
export function readable(v: number): string {
  let rest = Math.abs(Math.trunc(v));
  const words: string[] = [];
  for (const [size, name] of UNITS) {
    if (rest >= size) words.push(num(Math.floor(rest / size)) + name);
    rest %= size;
  }
  if (rest > 0 || words.length === 0) words.push(num(rest));
  return (v < 0 ? '−' : '') + words.join(' ');
}
