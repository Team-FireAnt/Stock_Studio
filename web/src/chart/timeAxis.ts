import type { BarTuple, MinuteFrame, PeriodFrame, Timeframe } from '../api/types';
import { endOf } from './bars';
import {
  barTime, dateOf, hourMinute, hourSecond, isMinutes, KRX_OPEN, minuteOf, monthDay, periodOf, periodStart, slotOf, spansDays, TF_SECONDS,
} from './time';

/** 시간 축에 적을 자리와 글자를 고른다. */

export interface TimeTick {
  index: number;
  label: string;
  /** 날짜나 달이 바뀌는 자리 */
  major: boolean;
}

type Bars = readonly BarTuple[];

/** 글자 사이의 거리(px). 틱은 초까지 적어서 글자가 길다 */
const GAP = 60;
const TICK_GAP = 66;

/**
 * 글자가 너무 붙지 않는 가장 촘촘한 간격으로 적는다.
 * 어디를 보고 있든 같은 봉에는 같은 글자가 붙어야 끌 때 글자가 깜빡이지 않는다. 그래서 자리를 화면의 왼쪽 끝부터 세지 않는다.
 */
export function timeTicks(bars: Bars, days: readonly number[], tf: Timeframe, from: number, to: number, barW: number): TimeTick[] {
  if (to < from) return [];
  const gap = (tf === 'tick' ? TICK_GAP : GAP) / barW;
  const out: TimeTick[] = [];
  for (const tick of candidates(bars, days, tf, from, to, gap)) {
    let last = out.at(-1);
    if (tick.major) while (last && !last.major && tick.index - last.index < gap * 0.75) {
      out.pop();
      last = out.at(-1);
    }
    if (tick.major || !last || tick.index - last.index >= gap * 0.75) out.push(tick);
  }
  const shown = out.filter((k) => k.index >= from && k.index <= to);
  // 봉이 한두 개뿐이거나 좁게 보여서 걸리는 자리가 없으면 마지막 봉의 시각이라도 적는다
  return shown.length ? shown : [{ index: to, label: alone(bars[to]!, tf, gap), major: false }];
}

function candidates(bars: Bars, days: readonly number[], tf: Timeframe, from: number, to: number, gap: number): Iterable<TimeTick> {
  if (tf === 'tick') return tradeTicks(bars, days, from, to, gap);
  const minutes = isMinutes(tf) ? minuteStep(tf, gap) : undefined;
  return minutes ? minuteTicks(bars, days, tf as MinuteFrame, minutes * 60, from, to + Math.ceil(gap)) : dateTicks(bars, days, tf, gap);
}

function alone(bar: BarTuple, tf: Timeframe, gap: number): string {
  const [t] = bar;
  if (isMinutes(tf) && minuteStep(tf, gap)) return hourMinute(endOf(bar, tf));
  if (tf === 'tick') return hourSecond(t);
  return tf === '1mo' ? barTime(t, tf) : tf === '1y' ? yearText(dateOf(t).y) : monthDay(t);
}

const yearText = (y: number) => `${y}년`;

/** 맨 앞 봉은 하루의 중간에서 잘려 있을 수 있어서, 장이 열릴 때의 봉이 아니면 날짜를 적지 않는다 */
const opensDay = (bars: Bars, i: number) => i > 0 || minuteOf(bars[0]![0]) <= KRX_OPEN;

// ---- 분봉 -------------------------------------------------------------------

const MINUTE_STEPS = [1, 3, 5, 10, 15, 30, 60, 120, 240];

/** 하루 안에서 몇 분마다 적을지. 네 시간마다로도 좁으면 없다 */
const minuteStep = (tf: MinuteFrame, gap: number) =>
  MINUTE_STEPS.find((m) => (m * 60) % TF_SECONDS[tf] === 0 && (m * 60) / TF_SECONDS[tf] >= gap);

/** 하루 안: 정한 분마다 시각을, 하루의 첫 봉에는 날짜를 적는다. 시각은 봉이 끝나는 시각이라서, 10:00 은 10:00 에 끝난 봉에 붙는다. */
function* minuteTicks(bars: Bars, days: readonly number[], tf: MinuteFrame, seconds: number, from: number, to: number): Generator<TimeTick> {
  const starts = new Set(days);
  const first = days.findLast((d) => d <= from) ?? 0;
  for (let i = first; i <= Math.min(to, bars.length - 1); i++) {
    const t = bars[i]![0];
    if (starts.has(i)) {
      if (opensDay(bars, i)) yield { index: i, label: monthDay(t), major: true };
    } else if (slotOf(endOf(bars[i]!, tf), seconds) !== slotOf(endOf(bars[i - 1]!, tf), seconds)) {
      yield { index: i, label: hourMinute(endOf(bars[i]!, tf)), major: false };
    }
  }
}

// ---- 하루보다 넓게 --------------------------------------------------------------

/** 적는 간격. days 는 그 사이에 있는 거래일의 수, months 는 몇 달마다인지다. 날마다와 주마다는 months 가 0 이다 */
const DATE_STEPS = [
  { days: 1, months: 0 }, { days: 5, months: 0 }, { days: 21, months: 1 }, { days: 63, months: 3 }, { days: 125, months: 6 },
  { days: 250, months: 12 }, { days: 500, months: 24 }, { days: 1_250, months: 60 }, { days: 2_500, months: 120 },
];
/** 봉 하나에 든 거래일의 수 */
const PERIOD_DAYS: Record<PeriodFrame, number> = { '1d': 1, '1w': 5, '1mo': 21, '1y': 250 };

/** 날, 주, 달, 해가 바뀌는 자리에 적는다. 여러 해마다 적을 때는 2020, 2025 처럼 그 수로 나누어떨어지는 해에 적는다. */
function* dateTicks(bars: Bars, days: readonly number[], tf: MinuteFrame | PeriodFrame, gap: number): Generator<TimeTick> {
  // 장 시작 전과 마감 뒤에도 거래되는 종목은 하루의 봉이 많다. 실제로 있는 봉을 센다
  const perDay = isMinutes(tf) ? bars.length / days.length : 1 / PERIOD_DAYS[tf];
  const step = DATE_STEPS.find((s) => s.days * perDay >= gap) ?? DATE_STEPS.at(-1)!;
  const look = (t: number) => ({ ...dateOf(t), monday: periodOf(t, '1w') });
  // 주·월·년 봉은 맨 앞 봉도 주나 달이나 해의 첫날이다. 다른 봉은 중간에서 잘려 있을 수 있어서 맨 앞에는 적지 않는다
  let before = !isMinutes(tf) && spansDays(tf) ? look(periodStart(periodOf(bars[0]![0], tf) - 1, tf)) : null;
  for (const i of days) {
    const t = bars[i]![0];
    const now = look(t);
    const newYear = before !== null && now.y !== before.y;
    const newMonth = before !== null && now.mo !== before.mo;
    const newWeek = before !== null && now.monday !== before.monday;
    before = now;
    if (newYear) {
      if (now.y % Math.max(step.months / 12, 1) === 0) yield { index: i, label: yearText(now.y), major: true };
    } else if (newMonth && step.months < 12) {
      if ((now.mo - 1) % Math.max(step.months, 1) === 0) yield { index: i, label: `${now.mo}월`, major: step.months === 0 };
    } else if (step.days === 1 || (step.days === 5 && newWeek)) {
      yield { index: i, label: monthDay(t), major: false };
    }
  }
}

// ---- 틱 ---------------------------------------------------------------------

/** 시각의 단위(초). 큰 것일수록 반듯하다 */
const ROUND = [3_600, 1_800, 600, 300, 60, 30, 10, 5, 1];

/** i 번 체결에서 시작하는 가장 큰 단위. 앞 체결과 같은 초이거나 맨 앞이면 0 */
const roundness = (bars: Bars, i: number) =>
  (i > 0 && ROUND.find((s) => slotOf(bars[i]![0], s) !== slotOf(bars[i - 1]![0], s))) || 0;

/**
 * 체결은 시간의 간격이 제각각이라 몇 초마다로 나눌 수 없다. 그래서 봉을 같은 수로 묶어 묶음마다 하나씩 적는다.
 * 묶음의 앞 1/3 안에서 가장 반듯한 시각이 시작되는 체결을 골라, 글자 사이가 gap 보다 좁아지지 않는다.
 */
function* tradeTicks(bars: Bars, days: readonly number[], from: number, to: number, gap: number): Generator<TimeTick> {
  const size = Math.ceil(gap * 1.5);
  const found: TimeTick[] = [];
  let before = '';
  for (let b = Math.max(0, Math.floor(from / size) - 1) * size; b <= to; b += size) {
    let index = b;
    let most = roundness(bars, b);
    for (let i = b + 1; i < Math.min(b + size / 3, bars.length); i++) {
      const round = roundness(bars, i);
      if (round > most) [index, most] = [i, round];
    }
    const label = (most < 60 ? hourSecond : hourMinute)(bars[index]![0]);
    if (label !== before) found.push({ index, label, major: false }); // 한 초에 체결이 몰리면 여러 묶음의 시각이 같다
    before = label;
  }
  const starts = days.filter((i) => i <= to && opensDay(bars, i));
  yield* [
    ...starts.map((index) => ({ index, label: monthDay(bars[index]![0]), major: true })),
    ...found.filter((k) => !starts.includes(k.index)),
  ].sort((a, b) => a.index - b.index);
}
