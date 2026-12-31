import { dayOf } from "@/lib/clock";
import type { TickRow, TradeStats } from "@/lib/types";

// 가격대별 거래량과 체결강도의 셈. 서버가 센 누적 거래량 다음의 체결만 더한다.

export interface PriceVolume { price: number; buy: number; sell: number; unknown: number }

export class TradeTally {
  readonly prices = new Map<number, PriceVolume>();
  /** 1분마다 [끝난 시각, 산 수량, 판 수량]. */
  readonly minutes: [t: number, buy: number, sell: number][] = [];
  buy = 0;
  sell = 0;
  day: string;
  private cum: number;

  constructor(stats: TradeStats) {
    this.day = stats.day;
    this.cum = stats.cum_volume;
    for (const [price, buy, sell, unknown] of stats.by_price.rows) {
      this.prices.set(price, { price, buy, sell, unknown });
      this.buy += buy;
      this.sell += sell;
    }
    for (const [t, buy, sell] of stats.by_minute.rows) this.minutes.push([t, buy, sell]);
  }

  /** 새 체결을 더한다. 앞과 이어지지 않거나 다음 날이 시작됐으면 false를 준다. 그때는 서버에 다시 묻는다. */
  follow(rows: readonly TickRow[]): boolean {
    const last = rows.at(-1);
    if (!last || dayOf(last[1]) < this.day) return true; // 어제 체결만 남아 있다
    if (dayOf(last[1]) > this.day) return false;
    let at = rows.length;
    while (at > 0 && rows[at - 1][4] > this.cum) at -= 1;
    if (at === rows.length) return true;
    const first = rows[at];
    if (first[4] - first[3] > this.cum) return false;
    for (const row of rows.slice(at)) {
      const [, t, price, volume, cum, side] = row;
      if (cum - volume > this.cum) return false;
      this.cum = cum;
      const spot = this.prices.get(price) ?? { price, buy: 0, sell: 0, unknown: 0 };
      spot[side] += volume;
      this.prices.set(price, spot);
      if (side === "unknown") continue;
      this[side] += volume;
      const end = (Math.floor(t / 60) + 1) * 60;
      let minute = this.minutes.at(-1);
      if (!minute || minute[0] < end) {
        minute = [end, 0, 0];
        this.minutes.push(minute);
      }
      minute[side === "buy" ? 1 : 2] += volume;
    }
    return true;
  }

  /** 체결강도(%). 산 체결의 수량 ÷ 판 체결의 수량. 판 것이 없으면 셀 수 없다. */
  get strength(): number | null {
    return this.sell > 0 ? (this.buy / this.sell) * 100 : null;
  }

  /** 그때까지 쌓인 체결강도의 흐름. */
  strengthLine(): [t: number, value: number][] {
    let buy = 0;
    let sell = 0;
    const line: [number, number][] = [];
    for (const [t, more, less] of this.minutes) {
      buy += more;
      sell += less;
      if (sell > 0) line.push([t, (buy / sell) * 100]);
    }
    return line;
  }
}

/** 가격이 많으면 몇 호가씩 묶는다. 비싼 것부터. */
export function groupPrices(prices: Iterable<PriceVolume>, step: (price: number) => number, most: number): PriceVolume[] {
  const all = [...prices].sort((a, b) => b.price - a.price);
  if (all.length <= most) return all;
  const width = Math.ceil(all.length / most);
  const groups = new Map<number, PriceVolume>();
  for (const spot of all) {
    const size = step(spot.price) * width;
    const price = Math.floor(spot.price / size) * size;
    const group = groups.get(price) ?? { price, buy: 0, sell: 0, unknown: 0 };
    group.buy += spot.buy;
    group.sell += spot.sell;
    group.unknown += spot.unknown;
    groups.set(price, group);
  }
  return [...groups.values()].sort((a, b) => b.price - a.price);
}
