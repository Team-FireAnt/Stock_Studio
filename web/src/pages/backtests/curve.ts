import type { BacktestResult, BacktestSummary, Epoch, Side, Trade } from '../../api/types';
import { md } from '../../format';

/** 자산 곡선의 계산. 그리기와 섞지 않아 따로 시험할 수 있다 */

const KST = 9 * 3_600;
const DAY = 86_400;
/** 하루의 거래 시간. 정규장 앞뒤의 프리마켓과 애프터마켓까지다 */
const OPEN = 8 * 3_600;
const SESSION = 12 * 3_600; // 08:00~20:00
/** 가로축의 하루가 몇 분인지 */
export const DAY_MINUTES = SESSION / 60;
/** 자산 곡선에 점을 찍는 간격(초) */
const EVERY = 300;

const dayOf = (t: Epoch) => Math.floor((t + KST) / DAY);

// ---- 가로축 ------------------------------------------------------------------

/** 거래일을 같은 폭으로 이어 붙인 가로축. 하루가 1이고, 밤과 쉬는 날은 자리를 차지하지 않는다 */
export interface Axis {
  /** 거래일마다 프리마켓이 열리는 시각 */
  opens: Epoch[];
  /** 마지막 기록이 놓이는 자리 */
  end: number;
  at: (t: Epoch) => number;
}

/** 기록에 나오는 날들로 만든다. 두 백테스트를 견줄 때는 둘 다 넣어 같은 축에 놓는다 */
export function axisOf(...curves: readonly BacktestResult['equity'][]): Axis {
  const days = [...new Set(curves.flatMap((c) => c.map(([t]) => dayOf(t))))].sort((a, b) => a - b);
  const order = new Map(days.map((day, i) => [day, i]));
  const at = (t: Epoch) => {
    const day = dayOf(t);
    const part = (t + KST - day * DAY - OPEN) / SESSION;
    return (order.get(day) ?? 0) + Math.max(0, Math.min(1, part));
  };
  return {
    opens: days.map((day) => day * DAY - KST + OPEN), at,
    // 장이 막 열렸을 때 돌리면 기록이 하나뿐이다. 그래도 가로축에 길이가 있어야 그린다
    end: Math.max(EVERY / SESSION, ...curves.map((c) => at(c.at(-1)![0]))),
  };
}

// ---- 값 --------------------------------------------------------------------

export interface Point {
  t: Epoch;
  x: number;
  /** 평가 금액 */
  value: number;
  /** 시작 금액과 견준 수익률(%) */
  pct: number;
  /** 같은 시각까지 코스피가 변한 정도(%) */
  index: number | null;
  /** 그때까지 가장 높았던 금액에서 내려온 폭(%). 0 이하 */
  fall: number;
}

/** 5분마다 하나씩만 남긴다. 그 5분 안의 마지막 기록이 그 칸의 값이다. 서버는 봉마다 적어서 1분봉 전략이면 1분마다 온다 */
export function everyFive(equity: BacktestResult['equity']): BacktestResult['equity'] {
  const last = new Map<number, BacktestResult['equity'][number]>();
  for (const row of equity) last.set(Math.ceil(row[0] / EVERY), row);
  return [...last.values()];
}

/** 평가 금액이나 코스피가 적힌 모든 때. 코스피는 5분마다 있고, 평가 금액이 빠진 때는 그대로였다는 뜻이다 */
export function pointsOf(result: Pick<BacktestResult, 'equity' | 'index'>, cash: number, axis: Axis): Point[] {
  const [money, market] = [new Map(everyFive(result.equity)), new Map(result.index)];
  const times = [...new Set([...money.keys(), ...market.keys()])].sort((a, b) => a - b);
  let value = cash;
  let top = cash;
  return times.map((t) => {
    value = money.get(t) ?? value;
    top = Math.max(top, value);
    return {
      t, x: axis.at(t), value, pct: (value / cash - 1) * 100,
      index: market.get(t) ?? null, fall: (value / top - 1) * 100,
    };
  });
}

/** 코스피를 함께 그릴 수 있는지. 몇 종목의 시세로만 돌렸으면 없다 */
export const hasIndex = (points: readonly Point[]) => points.some((p) => p.index !== null);

/** 꺾인 선. [가로 자리, 값] */
export type Line = [number, number][];

/** 모르는 값(null)이 있는 때는 건너뛰고 잇는다 */
export const lineOf = (points: readonly Point[], value: (p: Point) => number | null): Line =>
  points.flatMap((p) => {
    const v = value(p);
    return v === null ? [] : [[p.x, v]];
  });

/** 선 위의 높이. 선 밖이면 가까운 끝의 값 */
export function heightAt(line: Line, x: number): number {
  const right = line.findIndex(([at]) => at >= x);
  if (right <= 0) return line.at(right)![1];
  const [x0, y0] = line[right - 1]!;
  const [x1, y1] = line[right]!;
  return x1 === x0 ? y1 : y0 + ((x - x0) / (x1 - x0)) * (y1 - y0);
}

/** x 에 가장 가까운 기록의 번호 */
export function nearest(points: readonly Point[], x: number): number {
  let best = 0;
  points.forEach((p, i) => {
    if (Math.abs(p.x - x) < Math.abs(points[best]!.x - x)) best = i;
  });
  return best;
}

/** t 까지의 마지막 기록. 그 앞이면 null */
export const lastBy = (points: readonly Point[], t: Epoch): Point | null => points.findLast((p) => p.t <= t) ?? null;

// ---- 최대 낙폭 ----------------------------------------------------------------

/** 가장 많이 내려온 폭과 그때. 서버가 분마다, 그리고 체결될 때마다 잰다. 시각을 적기 전에 돌린 백테스트에는 때가 없다 */
export type Fall = Pick<BacktestSummary, 'mdd_pct' | 'mdd_t'>;

/** 낙폭의 선. 5분마다 적은 기록에는 가장 깊은 때가 빠져 있을 수 있어서, 그때를 알면 끼워 넣는다 */
export function fallLine(points: readonly Point[], axis: Axis, { mdd_pct, mdd_t }: Fall): Line {
  const line = lineOf(points, (p) => p.fall);
  if (mdd_t === null) return line;
  const next = points.findIndex((p) => p.t >= mdd_t);
  return line.toSpliced(next < 0 ? line.length : next, 0, [Math.min(axis.at(mdd_t), axis.end), mdd_pct]);
}

/** 최대 낙폭 아래에 적는 말. 언제인지 모르면 빈 말이다 */
export function fallText({ mdd_pct, mdd_t }: Fall): string {
  if (mdd_pct === 0) return '내려온 적이 없어요';
  return mdd_t === null ? '' : `${md(mdd_t)}에 가장 많이 내렸어요`;
}

// ---- 사고판 자리 ---------------------------------------------------------------

export interface Mark {
  side: Side;
  x: number;
  /** 한자리에 겹치는 거래들. 먼저 일어난 것부터 */
  trades: Trade[];
}

/** 사고판 때의 표시. 같은 방향의 표시가 gap 보다 가까우면 하나로 모은다 */
export function marksOf(trades: readonly Trade[], axis: Axis, gap: number): Mark[] {
  const gather = (side: Side, time: (t: Trade) => Epoch | null) => {
    const marks: Mark[] = [];
    const known = trades.flatMap((trade) => {
      const t = time(trade);
      return t === null ? [] : [{ trade, x: axis.at(t) }];
    });
    for (const { trade, x } of known.sort((a, b) => a.x - b.x)) {
      const last = marks.at(-1);
      if (last && x - last.x < gap) last.trades.push(trade);
      else marks.push({ side, x, trades: [trade] });
    }
    return marks;
  };
  return [...gather('buy', (t) => t.buy_t), ...gather('sell', (t) => t.sell_t)];
}

// ---- 날짜별 표 -----------------------------------------------------------------

export interface DayRow {
  /** 그날의 거래가 시작한 시각 */
  open: Epoch;
  /** 하루가 끝났을 때의 평가 금액 */
  value: number;
  pct: number;
  /** 그날 하루의 손익 */
  gain: number;
  index: number | null;
  /** 그날 산 거래의 수 */
  bought: number;
}

export function byDay(points: readonly Point[], trades: readonly Trade[], cash: number, axis: Axis): DayRow[] {
  let before = cash;
  return axis.opens.flatMap((open) => {
    const last = points.findLast((p) => dayOf(p.t) === dayOf(open));
    if (!last) return [];
    const row = {
      open, value: last.value, pct: last.pct, gain: last.value - before, index: last.index,
      bought: trades.filter((t) => dayOf(t.buy_t) === dayOf(open)).length,
    };
    before = last.value;
    return [row];
  });
}
