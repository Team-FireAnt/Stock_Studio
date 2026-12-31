// 숫자를 사람이 읽는 글로 바꾼다. 모르는 값은 지어내지 않고 줄표로 둔다(FE-RULE-02).

export const UNKNOWN = "–";
const MINUS = "−"; // 하이픈보다 넓어 더하기와 폭이 맞는다

const whole = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 0 });

function sign(value: number, text: string, plus: boolean): string {
  if (value < 0) return MINUS + text;
  return plus && value > 0 ? `+${text}` : text;
}

type Maybe = number | null | undefined;
const missing = (value: Maybe): value is null | undefined => value === null || value === undefined || !Number.isFinite(value);

export function number(value: Maybe, digits = 0): string {
  if (missing(value)) return UNKNOWN;
  const text = digits === 0 ? whole.format(Math.abs(value)) : Math.abs(value).toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return Math.abs(value) < 0.5 / 10 ** digits ? text : sign(value, text, false);
}

export function signed(value: Maybe, digits = 0): string {
  if (missing(value)) return UNKNOWN;
  const text = Math.abs(value).toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return Math.abs(value) < 0.5 / 10 ** digits ? text : sign(value, text, true);
}

export function percent(value: Maybe, digits = 2): string {
  return missing(value) ? UNKNOWN : `${signed(value, digits)}%`;
}

export function plainPercent(value: Maybe, digits = 1): string {
  return missing(value) ? UNKNOWN : `${number(value, digits)}%`;
}

export function won(value: Maybe): string {
  return missing(value) ? UNKNOWN : `${number(value)}원`;
}

export function signedWon(value: Maybe): string {
  return missing(value) ? UNKNOWN : `${signed(value)}원`;
}

export function shares(value: Maybe): string {
  return missing(value) ? UNKNOWN : `${number(value)}주`;
}

/** "3조", "2.6조", "7,741억", "9,320만", "8,100". 순위와 요약에 쓴다. */
export function short(value: Maybe): string {
  if (missing(value)) return UNKNOWN;
  const size = Math.abs(value);
  let text: string;
  if (size >= 1e12) {
    const jo = size / 1e12;
    text = `${jo >= 100 ? whole.format(jo) : trim(jo.toFixed(1))}조`;
  } else if (size >= 1e8) {
    const eok = size / 1e8;
    text = `${eok >= 10 ? whole.format(eok) : trim(eok.toFixed(1))}억`;
  } else if (size >= 1e4) {
    text = `${whole.format(size / 1e4)}만`;
  } else {
    text = whole.format(size);
  }
  return sign(value, text, false);
}

function trim(text: string): string {
  return text.endsWith(".0") ? text.slice(0, -2) : text;
}

export function shortWon(value: Maybe): string {
  return missing(value) ? UNKNOWN : `${short(value)}원`;
}

export function toneOf(value: Maybe): "up" | "down" | "flat" {
  if (missing(value) || value === 0) return "flat";
  return value > 0 ? "up" : "down";
}

/** 단위를 붙인 값. 조건 카드와 디버거가 쓴다(FE-JSON-12). */
export function withUnit(value: Maybe, unit: string): string {
  if (missing(value)) return "값 없음";
  if (unit === "원" || unit === "주") return `${number(value, Number.isInteger(value) ? 0 : 1)}${unit}`;
  if (unit === "%") return `${number(value, 2)}%`;
  return number(value, Number.isInteger(value) ? 0 : 2) + unit;
}

const STEPS: [limit: number, step: number][] = [[2_000, 1], [5_000, 5], [20_000, 10], [50_000, 50], [200_000, 100], [500_000, 500]];

/** 호가 단위. Backend/shared/tick_size.py와 같은 표다. */
export function tickSize(price: number): number {
  for (const [limit, step] of STEPS) if (price < limit) return step;
  return 1_000;
}

export function isValidPrice(price: number): boolean {
  return Number.isInteger(price) && price > 0 && price % tickSize(price) === 0;
}

/** 가까운 유효 가격으로 맞춘다. */
export function snapPrice(price: number): number {
  const step = tickSize(price);
  return Math.max(1, Math.round(price / step) * step);
}

/** 한 호가 위나 아래. 가격대가 바뀌는 곳에서는 바뀐 단위를 쓴다. */
export function stepPrice(price: number, direction: 1 | -1): number {
  if (!isValidPrice(price)) {
    const step = tickSize(price);
    const below = Math.floor(price / step) * step;
    return Math.max(1, direction === 1 ? below + step : below);
  }
  if (direction === 1) return price + tickSize(price);
  return Math.max(1, price - tickSize(price - 1));
}
