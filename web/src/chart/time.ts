import type { BarTuple, Epoch, MinuteFrame, PeriodFrame, Timeframe } from '../api/types';

/** 차트의 시각 계산. 한국은 서머타임이 없어 9시간만 더하면 된다. 봉이 2만 개라 느린 Intl 은 쓰지 않는다. */
const KST = 9 * 3_600;
const DAY = 86_400;

// ---- 봉의 단위 ----------------------------------------------------------------

export const TF_SECONDS: Record<MinuteFrame, number> = {
  '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1_800, '60m': 3_600, '120m': 7_200, '240m': 14_400,
};
export const MINUTES = Object.keys(TF_SECONDS) as MinuteFrame[];
export const TF_LABEL: Record<Timeframe, string> = {
  '1m': '1분', '3m': '3분', '5m': '5분', '10m': '10분', '15m': '15분', '30m': '30분', '60m': '60분', '120m': '120분', '240m': '240분',
  '1d': '일', '1w': '주', '1mo': '월', '1y': '년', tick: '틱',
};

export const isMinutes = (tf: Timeframe): tf is MinuteFrame => tf in TF_SECONDS;
/** 달력을 따라가는 단위. 봉의 시각은 그날, 그 주의 월요일, 그달의 1일, 그해의 1월 1일 09:00 이다. 휴일이어도 그렇게 적는다 */
export const isPeriod = (tf: Timeframe): tf is PeriodFrame => tf !== 'tick' && !isMinutes(tf);
/** 여러 날을 봉 하나로 묶은 단위. 주, 월, 년 */
export const spansDays = (tf: Timeframe) => isPeriod(tf) && tf !== '1d';
/** 차트를 부르는 이름. "5분봉", "주봉", "틱" */
export const frameName = (tf: Timeframe) => (tf === 'tick' ? TF_LABEL.tick : `${TF_LABEL[tf]}봉`);
/** 등락률을 잴 때 견주는 앞의 봉. 분봉과 틱은 앞 봉이 아니라 전날의 종가와 견준다 */
export const beforeName = (tf: Timeframe) => (tf === '1w' ? '지난주' : tf === '1mo' ? '지난달' : tf === '1y' ? '지난해' : '전날');

// ---- 날과 분 ------------------------------------------------------------------

/** 한국 시간 0시부터 seconds 초씩 나눈 칸의 번호. 하루가 나누어떨어지는 길이만 준다 */
export const slotOf = (t: Epoch, seconds: number) => Math.floor((t + KST) / seconds);
/** 1970-01-01 부터 센 한국 날짜 */
export const dayOf = (t: Epoch) => slotOf(t, DAY);
/** 한국 시간 0시부터 센 분. 09:00 은 540 */
export const minuteOf = (t: Epoch) => Math.floor(((t + KST) % DAY) / 60);
/** 그날 한국 시간 24시 */
export const dayEnd = (t: Epoch): Epoch => (dayOf(t) + 1) * DAY - KST;

export const KRX_OPEN = 9 * 60;
/** 종가 단일가 체결은 15:30 대에 찍히므로 정규장의 봉은 15:31 에 모두 끝난다 */
const REGULAR_END = 15 * 60 + 31;
/** 장 시작 전, 정규장, 장 마감 뒤가 끝나는 분 */
const PART_ENDS = [KRX_OPEN, REGULAR_END, 20 * 60];

/** 정규장의 봉인지 */
export const isRegular = (t: Epoch) => minuteOf(t) >= KRX_OPEN && minuteOf(t) < REGULAR_END;

/** 그날 09:00. 달력을 따라가는 봉은 이 시각으로 적는다 */
export const dayOpen = (t: Epoch): Epoch => dayOf(t) * DAY; // 한국의 09:00 은 협정 세계시 0시다

/** 1970-01-01 은 목요일이라, 3을 더하면 월요일이 7의 배수가 된다 */
const MONDAY = 3;

/** 시각이 속한 날, 주, 달, 해의 번호. 바로 다음 것은 1 크다. 날은 토요일과 일요일을 빼고 센다 */
export function periodOf(t: Epoch, tf: PeriodFrame): number {
  const day = dayOf(t) + MONDAY;
  if (tf === '1d') return Math.floor(day / 7) * 5 + Math.min(day % 7, 5);
  if (tf === '1w') return Math.floor(day / 7);
  const { y, mo } = dateOf(t);
  return tf === '1mo' ? y * 12 + mo - 1 : y;
}

/** periodOf 의 반대. 그 봉의 시각이다 */
export function periodStart(n: number, tf: PeriodFrame): Epoch {
  if (tf === '1d') return (Math.floor(n / 5) * 7 + (n % 5) - MONDAY) * DAY;
  if (tf === '1w') return (n * 7 - MONDAY) * DAY;
  return (tf === '1mo' ? Date.UTC(Math.floor(n / 12), n % 12) : Date.UTC(n, 0)) / 1_000;
}

/** 봉이 끝나는 시각. 분봉은 09:00 부터 세고, 장 시작 전과 정규장과 장 마감 뒤의 경계를 넘지 않는다. */
export function barEnd(t: Epoch, tf: Timeframe): Epoch {
  if (tf === 'tick') return Math.floor(t) + 1; // 체결 시각은 초까지만 있다
  const midnight = dayEnd(t) - DAY;
  if (tf === '1d') return midnight + REGULAR_END * 60;
  if (isPeriod(tf)) return dayEnd(periodStart(periodOf(t, tf) + 1, tf)) - DAY;
  const open = midnight + KRX_OPEN * 60;
  const end = open + (Math.floor((t - open) / TF_SECONDS[tf]) + 1) * TF_SECONDS[tf];
  const close = PART_ENDS.find((m) => minuteOf(t) < m);
  return close === undefined ? end : Math.min(end, midnight + close * 60);
}

/** 정규장 하루의 1분봉 수. 09:00~15:19 와 종가 단일가의 15:30 */
const SESSION_BARS = 381;
/** 정규장 하루의 봉 수 */
const barsPerDay = (tf: MinuteFrame) => Math.ceil((SESSION_BARS * 60) / TF_SECONDS[tf]);

/** 밤과 주말을 빼고 센 봉 번호. 아직 없는 봉이 몇 개나 떨어져 있는지 어림할 때 쓴다. 휴장일은 모르므로 그만큼 어긋난다. */
export function sessionBar(t: Epoch, tf: MinuteFrame | PeriodFrame): number {
  if (isPeriod(tf)) return periodOf(t, tf);
  const inDay = Math.floor(((minuteOf(t) - KRX_OPEN) * 60) / TF_SECONDS[tf]);
  return periodOf(t, '1d') * barsPerDay(tf) + Math.max(0, Math.min(inDay, barsPerDay(tf) - 1));
}

/** sessionBar 의 반대. 그 번호의 봉이 시작하는 시각 */
export function sessionTime(n: number, tf: MinuteFrame | PeriodFrame): Epoch {
  if (isPeriod(tf)) return periodStart(n, tf);
  const day = Math.floor(n / barsPerDay(tf));
  return periodStart(day, '1d') + (n - day * barsPerDay(tf)) * TF_SECONDS[tf];
}

/** 봉마다 날짜가 바뀌는지 본다. 돌려주는 것은 하루의 첫 봉 번호들이다. */
export function dayStarts(bars: readonly BarTuple[]): number[] {
  const out: number[] = [];
  let day = NaN;
  for (let i = 0; i < bars.length; i++) {
    const d = dayOf(bars[i]![0]);
    if (d !== day) out.push(i);
    day = d;
  }
  return out;
}

// ---- 글자 ------------------------------------------------------------------

const two = (n: number) => String(n).padStart(2, '0');

export function dateOf(t: Epoch) {
  const d = new Date((t + KST) * 1_000);
  return { y: d.getUTCFullYear(), mo: d.getUTCMonth() + 1, d: d.getUTCDate(), week: '일월화수목금토'[d.getUTCDay()]! };
}
/** "10:08" */
export const hourMinute = (t: Epoch) => `${two(Math.floor(minuteOf(t) / 60))}:${two(minuteOf(t) % 60)}`;
/** "10:08:02" */
export const hourSecond = (t: Epoch) => `${hourMinute(t)}:${two(Math.floor(t % 60))}`;
/** "12-23" */
export const monthDay = (t: Epoch) => `${two(dateOf(t).mo)}-${two(dateOf(t).d)}`;

/** "10:08", 초가 있으면 "10:08:02" */
export const clock = (t: Epoch) => (t % 60 ? hourSecond(t) : hourMinute(t));

/** 봉을 가리키는 시각. "12-23 (수) 10:07", "2026-12-23 (수)", "2026-12-21 주", "2026-12", "2026", 틱은 "12-23 (수) 10:07:00" */
export function barTime(t: Epoch, tf: Timeframe): string {
  const { y, mo, week } = dateOf(t);
  switch (tf) {
    case '1y': return String(y);
    case '1mo': return `${y}-${two(mo)}`;
    case '1w': return `${y}-${monthDay(t)} 주`;
    case '1d': return `${y}-${monthDay(t)} (${week})`;
    case 'tick': return `${monthDay(t)} (${week}) ${hourSecond(t)}`;
    default: return `${monthDay(t)} (${week}) ${clock(t)}`;
  }
}

/** 봉이 끝날 때까지 남은 시간. "00:32", 한 시간이 넘으면 "1:05:12" */
export function countdown(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds));
  const rest = `${two(Math.floor((s % 3_600) / 60))}:${two(s % 60)}`;
  return s >= 3_600 ? `${Math.floor(s / 3_600)}:${rest}` : rest;
}
