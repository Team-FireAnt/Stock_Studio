import type { Epoch } from './api/types';

/** 숫자와 시각을 화면 글자로 바꾸는 규칙. 모르는 값(null)은 언제나 "–" 이다. */
export const NONE = '–';

// signDisplay 를 정하지 않으면 -0.4 를 "-0" 으로 적는다
const whole = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 0, signDisplay: 'negative' });
const tenth = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 });

/** 1234567 → "1,234,567" */
export const num = (v: number | null | undefined) => (v == null ? NONE : whole.format(v));
/** 1234567 → "1,234,567원" */
export const won = (v: number | null | undefined) => (v == null ? NONE : `${whole.format(v)}원`);
/** 1234567 → "+1,234,567원". 0 에는 부호를 붙이지 않는다 */
export const signedWon = (v: number | null | undefined) =>
  (v == null ? NONE : `${sign(Math.abs(v) < 0.5 ? 0 : v)}${whole.format(Math.abs(v))}원`);
/** 3.456 → "+3.46%" */
export const pct = (v: number | null | undefined, digits = 2) =>
  v == null || !Number.isFinite(v) ? NONE : `${sign(Number(v.toFixed(digits)))}${Math.abs(v).toFixed(digits)}%`;
/** 부호 없는 비율. 46.12 → "46.1%" */
export const share = (v: number | null | undefined, digits = 1) => (v == null ? NONE : `${v.toFixed(digits)}%`);

function sign(v: number) {
  return v > 0 ? '+' : v < 0 ? '−' : '';
}

/** 작은 단위부터. 셋째 수부터는 소수를 적지 않는다 */
const UNITS = [[1, '', 0], [1e4, '만', 100], [1e8, '억', 100], [1e12, '조', 10]] as const;

/**
 * 큰 금액과 수량을 짧게. 321_000_000_000 → "3,210억", 2_600_000 → "260만", 1_234_000_000_000 → "1.2조"
 * 반올림해서 10,000 이 되면 윗단위로 적는다. 99_999_999 는 "10,000만" 이 아니라 "1억" 이다.
 */
export function short(v: number | null | undefined): string {
  if (v == null) return NONE;
  let text = '';
  for (const [size, name, plain] of UNITS) {
    const n = Math.abs(v) / size;
    const shown = n >= plain ? Math.round(n) : Math.round(n * 10) / 10;
    text = tenth.format(shown) + name;
    if (shown < 10_000) break;
  }
  return (v < 0 && text !== '0' ? '−' : '') + text;
}

/** 오름 1, 내림 -1, 그대로이거나 모름 0. 색을 고를 때 쓴다 */
export const direction = (v: number | null | undefined): -1 | 0 | 1 => (v == null || v === 0 ? 0 : v > 0 ? 1 : -1);

// ---- 시각: 보는 사람의 컴퓨터 시간대와 상관없이 한국 시간 ----

const parts = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Seoul', hourCycle: 'h23',
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
});

export interface Kst {
  day: string; // 2026-12-24
  y: string; mo: string; d: string; h: string; mi: string; s: string;
}
export function kst(t: Epoch): Kst {
  const p: Record<string, string> = {};
  for (const { type, value } of parts.formatToParts(t * 1000)) p[type] = value;
  return { day: `${p.year}-${p.month}-${p.day}`, y: p.year!, mo: p.month!, d: p.day!, h: p.hour!, mi: p.minute!, s: p.second! };
}
/** 09:31 */
export const hm = (t: Epoch | null | undefined) => (t == null ? NONE : `${kst(t).h}:${kst(t).mi}`);
/** 09:31:07 */
export const hms = (t: Epoch | null | undefined) => (t == null ? NONE : `${kst(t).h}:${kst(t).mi}:${kst(t).s}`);
/** 12-24 */
export const md = (t: Epoch | null | undefined) => (t == null ? NONE : `${kst(t).mo}-${kst(t).d}`);
/** 12-24 09:31 */
export const mdhm = (t: Epoch | null | undefined) => (t == null ? NONE : `${md(t)} ${hm(t)}`);
/** "2026-12-24" → 그날 한국 시간 hh:mm 의 epoch 초 */
export const kstEpoch = (day: string, time = '00:00') => Date.parse(`${day}T${time}:00+09:00`) / 1000;

const week = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', weekday: 'short' });
const date = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric' });
/** "2026-12-24" → "12월 24일" */
export const shortDay = (day: string) => date.format(kstEpoch(day) * 1000);
/** "2026-12-24" → "12월 24일 (목)" */
export const longDay = (day: string) => week.format(kstEpoch(day) * 1000);

/** 272 → "4분 32초" */
export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return NONE;
  const s = Math.round(seconds);
  if (s < 60) return `${s}초`;
  if (s < 3600) return s % 60 ? `${Math.floor(s / 60)}분 ${s % 60}초` : `${s / 60}분`;
  return `${Math.floor(s / 3600)}시간 ${Math.floor((s % 3600) / 60)}분`;
}
