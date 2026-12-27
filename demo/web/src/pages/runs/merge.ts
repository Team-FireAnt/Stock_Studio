import type { BarTuple, Drawings, Epoch, Order, Run, RunPatch } from '../../api/types';

/** 화면이 들고 있는 실행 하나. 서버의 Run 에 그 뒤로 온 조각을 합치고, 차트와 시간 막대에 쓸 것을 함께 모은다. */
export interface RunView {
  run: Run;
  /** 재생에서 종목마다 지금 만들어지는 1분봉. 끝난 봉은 REST 로 읽으므로 이것만 있으면 된다 */
  growing: Readonly<Record<string, BarTuple>>;
  /** 이 화면에서 본 체결. 되감아도 남겨 두어, 시간 막대에서 다시 찾아갈 수 있게 한다 */
  seen: Order[];
}

/** 서버에서 전부 읽은 실행으로 바꾼다. before 는 바로 전까지 보던 것이다. */
export function viewOf(run: Run, before: RunView | null): RunView {
  const { growing, seen } = before?.run.id === run.id ? before : { growing: {}, seen: [] };
  const rewound = before !== null && run.clock < before.run.clock; // 되감은 뒤의 화면에 나중 봉이 남으면 안 된다
  return remember({ run, growing: rewound ? {} : growing, seen });
}

/** 실행 중에 온 조각 하나를 합친다. 같은 조각을 두 번 합쳐도 결과가 같다. */
export function apply(view: RunView, patch: RunPatch): RunView {
  const { run } = view;
  const next: Run = {
    ...run,
    clock: patch.clock, status: patch.status, status_note: patch.status_note, speed: patch.speed,
    lights: put(run.lights, patch.lights, (l) => l.id),
    met: patch.met === undefined ? run.met : patch.met, // null 도 값이다. 사지 않는 전략이라는 뜻이다
    events: put(run.events, patch.events, (e) => e.seq),
    orders: put(run.orders, patch.orders, (o) => o.id),
    trades: put(run.trades, patch.trades, (t) => t.no),
    drawings: patch.drawings ? addDrawings(run.drawings, patch.drawings) : run.drawings,
    account: patch.account ?? run.account,
    market_pct: patch.market_pct ?? run.market_pct,
    market: patch.market_pct ? addMarket(run.market, patch.clock, patch.market_pct.KOSPI) : run.market,
  };
  return remember(addBars({ ...view, run: next }, patch));
}

/** 전부 읽는 사이에 온 조각을 합친다. 그보다 먼저 만들어진 조각은 이미 들어 있으므로, Run 에 없는 봉만 꺼내 쓴다. */
export function catchUp(view: RunView, patches: readonly RunPatch[]): RunView {
  const from = view.run.clock;
  return patches.reduce((v, p) => (p.clock >= from ? apply(v, p) : addBars(v, p)), view);
}

/** 조각을 놓쳤는지. 사건의 번호는 하나씩 커지므로 건너뛰었으면 그 사이의 것을 받지 못한 것이다. */
export function missed(run: Run, patch: RunPatch): boolean {
  const next = patch.events?.[0];
  return next !== undefined && next.seq > (run.events.at(-1)?.seq ?? 0) + 1;
}

// ---- 차트에 넣을 것 ---------------------------------------------------------------

/** 끝난 봉 뒤에 지금 만들어지는 봉을 붙인다. */
export function withGrowing(closed: BarTuple[], growing: BarTuple | undefined): BarTuple[] {
  return growing && growing[0] > (closed.at(-1)?.[0] ?? -Infinity) ? [...closed, growing] : closed;
}

/**
 * 차트에 겹칠 코스피 선. 서버는 분이 끝난 시각에 적고 차트는 봉이 시작한 시각에 놓으므로 1분을 당긴다.
 * 지금 만들어지는 봉의 값은 봉이 끝나야 알 수 있어서, 마지막으로 아는 값을 둔다. 전략의 시계는 몇 초 늦어서
 * 새 봉이 먼저 생기므로 그다음 봉까지 둔다.
 */
export function marketLine(points: Run['market']): [Epoch, number][] {
  const last = points.at(-1);
  return last ? [...points.map(([t, v]): [Epoch, number] => [t - 60, v]), last, [last[0] + 60, last[1]]] : [];
}

// ---- 조각 합치기 ----------------------------------------------------------------

/** 같은 열쇠의 것은 바꾸고 새것은 뒤에 붙인다. 새것이 없으면 받은 목록을 그대로 돌려줘서 다시 그리지 않게 한다. */
function put<T>(
  list: T[],
  fresh: readonly T[] | undefined,
  key: (x: T) => string | number,
  merge: (old: T, now: T) => T = (_, now) => now,
): T[] {
  if (!fresh?.length) return list;
  const out = [...list];
  const places = new Map(out.map((x, i) => [key(x), i]));
  for (const now of fresh) {
    const i = places.get(key(now));
    if (i === undefined) places.set(key(now), out.push(now) - 1);
    else out[i] = merge(out[i]!, now);
  }
  return out;
}

/** 새로 그린 것을 있던 그림에 잇는다. 이어지는 배경은 같은 시작 봉에 새 끝 봉으로 온다. */
function addDrawings(all: Drawings, fresh: Drawings): Drawings {
  const owner = (d: { id: string; symbol: string }) => `${d.id} ${d.symbol}`;
  return {
    interval: fresh.interval,
    plots: put(all.plots, fresh.plots, owner, (old, now) => ({
      ...now, points: put(old.points, now.points, ([t]) => t),
    })),
    hlines: put(all.hlines, fresh.hlines, (h) => h.id),
    highlights: put(all.highlights, fresh.highlights, owner, (old, now) => ({
      ...now, ranges: put(old.ranges, now.ranges, ([from]) => from),
    })),
    marks: put(all.marks, fresh.marks, owner, (old, now) => ({
      ...now, times: put(old.times, now.times, (t) => t),
    })),
  };
}

function addBars(view: RunView, { bars = [] }: RunPatch): RunView {
  if (!bars.length || view.run.mode !== 'replay') return view; // 모의투자의 차트는 실시간 봉을 따로 받는다
  return { ...view, growing: { ...view.growing, ...Object.fromEntries(bars.map(({ symbol, bar }) => [symbol, bar])) } };
}

/** 분이 끝나고 이만큼(초) 뒤에 그 분의 값이 정해진다(docs/engine.md) */
const GRACE_S = 2;

/** 조각에는 막 끝난 분의 코스피 하나만 온다. 서버가 처음에 준 선의 뒤에 잇는다. */
function addMarket(line: Run['market'], clock: Epoch, value: number | null): Run['market'] {
  const t = Math.floor((clock - GRACE_S) / 60) * 60;
  return value === null || t <= (line.at(-1)?.[0] ?? -Infinity) ? line : [...line, [t, value]];
}

/** 되감으면 서버에서 사라지는 체결을 적어 둔다. */
function remember(view: RunView): RunView {
  const known = new Set(view.seen.map(sameOrder));
  const fresh = view.run.orders.filter((o) => o.filled > 0 && !known.has(sameOrder(o)));
  return fresh.length ? { ...view, seen: [...view.seen, ...fresh] } : view;
}

/** 같은 날에 같은 코드를 다시 돌리므로, 되감은 뒤에도 같은 시각에 같은 주문이 나온다. 번호는 처음부터 다시 매긴다. */
const sameOrder = (o: Order) => `${o.t} ${o.symbol} ${o.side}`;
