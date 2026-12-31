import type { CardSection, Chip } from '../api/types';

/**
 * 카드의 값 하나를 코드 글자("30000KRW")와 고치는 칸의 값(30000), 화면 글자("30,000원") 사이에서 바꾼다.
 * 코드에 쓰기 전에 말이 안 되는 값을 여기서 거른다. 뜻이 맞는지(한도, 없는 종목)는 컴파일러가 다시 본다.
 */
export type ChipKind = Chip['kind'];

/** 고치는 칸의 이름 */
export const LABELS: Record<ChipKind, string> = {
  ratio: '비율', krw: '금액', shares: '수량', minutes: '시간', bars: '봉 개수', number: '숫자',
  stock: '종목', theme: '테마', time: '시각', color: '색', text: '글자',
};

interface NumberRule {
  /** 화면에서 숫자 뒤에 붙는 말 */
  unit: string;
  /** 코드에서 숫자 뒤에 붙는 글자 */
  suffix: string;
  /** 소수점 아래 자릿수. 언어의 숫자가 소수 6자리라서 비율은 4자리까지다 */
  digits: number;
  /** − + 버튼이 한 번에 바꾸는 크기 */
  step: number | ((value: number) => number);
}
/** 앞에서 두 번째 자리의 한 칸. 30,000 은 1,000 씩, 2,500,000 은 100,000 씩 바뀐다 */
const secondDigit = (value: number) => 10 ** Math.max(0, Math.floor(Math.log10(Math.max(1, Math.abs(value)))) - 1);
export const NUMBERS = {
  ratio: { unit: '%', suffix: '%', digits: 4, step: 0.5 },
  krw: { unit: '원', suffix: 'KRW', digits: 0, step: secondDigit },
  shares: { unit: '주', suffix: 'shares', digits: 0, step: 1 },
  minutes: { unit: '분', suffix: 'm', digits: 0, step: 1 },
  bars: { unit: '봉', suffix: '', digits: 0, step: 1 },
  number: { unit: '', suffix: '', digits: 6, step: 1 },
} satisfies Partial<Record<ChipKind, NumberRule>>;
export type NumberKind = keyof typeof NUMBERS;
export type WordKind = Exclude<ChipKind, NumberKind>;

export const isNumber = (kind: ChipKind): kind is NumberKind => kind in NUMBERS;

/** 코드의 color= 이름과 화면 이름. 순서가 고르는 칸의 순서다 */
export const COLORS: Record<string, string> = {
  yellow: '노란색', orange: '주황색', red: '빨간색', pink: '분홍색', purple: '보라색',
  blue: '파란색', teal: '청록색', green: '초록색', gray: '회색',
};

// ---- 코드에서 읽기. 그 종류의 값으로 적혀 있지 않으면 null ----

/** "30000KRW" → 30000 */
export function readNumber(kind: NumberKind, source: string): number | null {
  const { suffix } = NUMBERS[kind];
  const number = source.slice(0, source.length - suffix.length);
  return source.endsWith(suffix) && /^-?(0|[1-9]\d*)(\.\d+)?$/.test(number) ? Number(number) : null;
}

/** "\"HBM\"" → "HBM", "yellow" → "yellow" */
export function readWord(kind: WordKind, source: string): string | null {
  if (kind === 'color') return Object.hasOwn(COLORS, source) ? source : null;
  return /^"(?:[^"\\\n]|\\["\\])*"$/.test(source) ? source.slice(1, -1).replace(/\\(.)/g, '$1') : null;
}

const grouped = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 6 });

/** 1억 원부터는 0 을 세지 않게 "1.5억원", "12,300만원"으로 쓴다. 고치는 값이므로 반올림하지 않는다 */
function won(value: number): string {
  const big = Math.abs(value) >= 1e8;
  if (big && value % 1e7 === 0) return `${grouped.format(value / 1e8)}억원`;
  if (big && value % 1e3 === 0) return `${grouped.format(value / 1e4)}만원`;
  return `${grouped.format(value)}원`;
}

/** 카드에 보여 줄 글자. 컴파일러가 쓰는 모양과 같다. "30000KRW" → "30,000원", "yellow" → "노란색" */
export function toText(kind: ChipKind, source: string): string | null {
  if (isNumber(kind)) {
    const value = readNumber(kind, source);
    if (value === null) return null;
    return kind === 'krw' ? won(value) : grouped.format(value) + NUMBERS[kind].unit;
  }
  const word = readWord(kind, source);
  return kind === 'color' && word ? COLORS[word]! : word;
}

// ---- 코드로 쓰기 ----

export type Written = { source: string; problem?: undefined } | { source?: undefined; problem: string };

/** 값이 놓인 자리. 같은 비율이라도 익절에는 음수를 쓸 수 없고 등락률 조건에는 쓸 수 있다 */
export interface Place {
  section: CardSection;
  /** 코드에서 바로 앞에 빼기가 있는지. 음수를 넣으면 뜻이 뒤집힌다 */
  negated: boolean;
  /** 이 값을 받는 함수나 인자. stop_loss(target, 1.5%, max_slip=2%) 의 1.5% 는 stop_loss, 2% 는 max_slip */
  into: string;
}

/** 글자와 주석을 뺀 코드 */
export const bare = (code: string) => code.replace(/"(?:[^"\\\n]|\\.)*"|\/\/[^\n]*/g, '');

/** before 는 코드에서 그 값 앞에 있는 글자 전부다 */
export function placeOf(section: CardSection, before: string): Place {
  const call = openCall(bare(before));
  const argument = call && /(\w+)\s*=\s*$/.exec(before)?.[1];
  return { section, negated: /-\s*$/.test(before), into: argument || call };
}

/** 아직 닫지 않은 괄호 앞의 함수. "sell(top(picks, 2), " 이면 sell */
function openCall(before: string): string {
  let closed = 0;
  for (let i = before.length - 1; i >= 0; i--) {
    if (before[i] === ')') closed++;
    else if (before[i] === '(' && closed-- === 0) return /\w*$/.exec(before.slice(0, i))![0];
  }
  return '';
}

/** 견주는 값이 아니라 주문이나 규칙의 크기를 받는 자리 */
const SIZES = new Set(['buy', 'sell', 'take_profit', 'stop_loss', 'max_hold', 'max_slip', 'top']);
/** 조건 안에서 다른 값과 견주는 숫자인지 */
const isCompared = ({ section, into }: Place) =>
  !SIZES.has(into) && ['when', 'sell', 'chart', 'signal'].includes(section);

export const canBeNegative = (kind: NumberKind, place: Place) =>
  isCompared(place) && !place.negated && (kind === 'ratio' || kind === 'krw' || kind === 'number');

/** 조건은 0과 견줄 수 있고, "0% 넘게 비싸면 사지 않기"도 말이 된다. 나머지는 0이면 아무 일도 하지 않는 규칙이 된다 */
function canBeZero(kind: NumberKind, place: Place): boolean {
  if (kind === 'minutes' || kind === 'bars') return false;
  return isCompared(place) || (kind === 'ratio' && (place.section === 'buy' || place.into === 'max_slip'));
}

/** 쓸 수 있는 소수점 아래 자릿수. 사는 방법에 있는 숫자는 살 종목의 개수뿐이다 */
export const digitsOf = (kind: NumberKind, place: Place) =>
  kind === 'number' && (place.section === 'buy' || place.into === 'top') ? 0 : NUMBERS[kind].digits;

/** 가장 큰 값과, 넘었을 때 할 말. 넘는 값을 쓰면 컴파일러가 그 문장을 읽지 못해서 카드가 사라지고, 카드에서는 다시 고칠 수 없게 된다 */
function mostOf(kind: NumberKind, { into }: Place): [number, string] {
  if (kind === 'bars') return [65_535, '65,535봉까지만 쓸 수 있어요.'];
  if (kind === 'ratio' && into === 'stop_loss') return [99.9999, '손절 비율은 100%보다 작아야 해요.'];
  if (kind === 'ratio' && into === 'sell') return [100, '가진 것의 100%까지만 팔 수 있어요.'];
  if (kind === 'ratio' && into === 'max_slip') return [30, '30%까지만 쓸 수 있어요.'];
  return [9_000_000_000_000, '너무 큰 값이에요.']; // 언어가 담을 수 있는 가장 큰 수는 약 9.2조다
}

export function writeNumber(kind: NumberKind, value: number | null, place: Place): Written {
  if (value === null) return { problem: '숫자를 적어 주세요.' };
  if (value < 0 && !canBeNegative(kind, place)) return { problem: '0보다 작은 값은 쓸 수 없어요.' };
  if (value === 0 && !canBeZero(kind, place)) return { problem: '0보다 큰 값을 적어 주세요.' };
  const [most, problem] = mostOf(kind, place);
  if (Math.abs(value) > most) return { problem };
  return { source: String(value) + NUMBERS[kind].suffix };
}

/** 글자를 코드의 문자열로 적는다. 안에 든 따옴표와 역슬래시 앞에는 역슬래시를 붙인다 */
export const quoted = (text: string) => `"${text.replace(/["\\]/g, '\\$&')}"`;

/** 색 이름이 아니면 따옴표로 감싼다 */
export function writeWord(kind: WordKind, word: string): Written {
  const text = word.trim();
  if (kind === 'color') return { source: text };
  if (!text) return { problem: kind === 'time' ? '시각을 적어 주세요.' : '글자를 적어 주세요.' };
  if (kind === 'time') return writeTime(text);
  return { source: quoted(text) };
}

/** 코드의 시각은 "09:30" 한 가지 모양이다. 치기 쉽게 9:30 과 930 도 받는다 */
function writeTime(text: string): Written {
  const [, hour, minute] = /^(\d{1,2}):?(\d{2})$/.exec(text) ?? [];
  if (!hour || !minute || Number(hour) > 23 || Number(minute) > 59) return { problem: '없는 시각이에요. 14:30처럼 적어 주세요.' };
  return { source: `"${hour.padStart(2, '0')}:${minute}"` };
}
