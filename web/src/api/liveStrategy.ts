import { ApiError, unlinked } from './client';
import { marketDelete, marketGet, marketPost } from './market';
import type { TeamRunRequest } from './strategyRequests';
import type { TeamError, TeamResult } from './strategyResult';
import type { Side } from './types';

/**
 * 전략을 장중에 켜 두고, 봉이 끝날 때마다 새로 생긴 결과를 받는다(#115).
 * 켜 둔 전략과 결과는 시세 서버의 메모리에만 있다. 서버가 다시 켜지면 사라지고, 그때 묻는 번호는 404 다.
 * 모의로만 사고판다. 실제 주문은 어디에도 나가지 않는다.
 */

/** 매매 전략(trade)과 차트 전략(chart). 종류마다 하나만 켤 수 있다 */
export type LiveKind = 'trade' | 'chart';
/** on 켜져 있다, off 껐다, error 돌다가 멈췄다(까닭은 errors) */
export type LiveState = 'on' | 'off' | 'error';

/** 켤 때 보내는 것. 지난 며칠에 돌릴 때(#89)에서 기간만 뺀 것이다 */
export type TeamLiveRequest = Omit<TeamRunRequest, 'from' | 'to'>;

export interface TeamLiveStarted {
  ok: boolean;
  /** 켜지 못했으면 null */
  id: string | null;
  errors: TeamError[];
}

/** 켜져 있는 것 하나. 켤 때 보낸 값이 함께 온다 */
export interface TeamLiveRow extends TeamLiveRequest {
  id: string;
  kind: LiveKind;
  state: LiveState;
  /** "2026-12-29T10:31:00+09:00" */
  started_at: string;
  errors: TeamError[];
}

/** 다음 봉의 시가에 체결될 주문. 종목마다 하나까지 있다 */
export interface TeamPendingOrder {
  code: string;
  side: Side;
  shares: number;
  /** 주문을 낸 봉의 종가 */
  signal_price?: number | null;
}

export interface TeamLiveAnswer {
  id: string;
  state: LiveState;
  errors: TeamError[];
  /** 다음에 after 로 넣을 값 */
  next: number;
  /** 늘 지금 기다리는 것 전부다 */
  pending_orders: TeamPendingOrder[];
  /** after 뒤에 새로 생긴 것만 담겨 있다 */
  result: TeamResult;
}

const PATH = '/strategy/live';
const KIND: Record<LiveKind, string> = { trade: '매매', chart: '차트' };

/** 코드의 종류. 서버와 같은 방법으로 본다 */
export const kindWord = (kind: LiveKind) => `${KIND[kind]} 전략`;

/** 서버가 다시 켜져서 켜 둔 전략이 사라졌다 */
export class LiveGone extends ApiError {
  constructor() {
    super('시세 서버가 다시 켜져서 켜 둔 전략이 사라졌어요. 다시 켜 주세요.', 404);
  }
}
/** 같은 종류의 전략이 이미 켜져 있다 */
export class LiveTaken extends ApiError {
  constructor(kind: LiveKind | null) {
    super(`이미 켜져 있는 ${kind ? kindWord(kind) : '전략'}이 있어요. 켜 둔 것을 먼저 꺼 주세요.`, 409);
  }
}
/** 코드가 틀려서 켜지 못했다 */
export class LiveRefused extends ApiError {
  constructor(readonly errors: readonly TeamError[]) {
    const said = errors.map((e) => (e.line === null ? e.message : `${e.line}번째 줄: ${e.message}`)).join(' ');
    super(said || '전략을 켜지 못했어요.', 400);
  }
}

const status = (e: unknown) => (e instanceof ApiError ? e.status : null);
/** 서버에 그 주소가 없으면 받을 곳이 없는 것으로 본다 */
const orUnlinked = (e: unknown): never => {
  throw status(e) === 404 ? unlinked() : e;
};
/** 번호를 물었는데 없으면 서버가 다시 켜진 것이다 */
const orGone = (e: unknown): never => {
  throw status(e) === 404 ? new LiveGone() : e;
};

/** 켠다. 코드가 틀리면 LiveRefused, 같은 종류가 이미 켜져 있으면 LiveTaken 이다 */
export async function startLive(request: TeamLiveRequest, kind: LiveKind | null = null, signal?: AbortSignal): Promise<string> {
  const started = await marketPost<TeamLiveStarted>(PATH, request, signal).catch((e: unknown) => {
    if (status(e) === 409) throw new LiveTaken(kind);
    return orUnlinked(e);
  });
  if (!started.ok || started.id === null) throw new LiveRefused(started.errors ?? []);
  return started.id;
}

/** 켜져 있는 것. 꺼진 것도 같은 종류를 새로 켤 때까지 남아 있다 */
export const listLive = (signal?: AbortSignal): Promise<TeamLiveRow[]> =>
  marketGet<{ strategies: TeamLiveRow[] }>(PATH, {}, signal).then((answer) => answer.strategies ?? [], orUnlinked);

/** after 뒤에 생긴 결과. 처음에는 0 을, 다음부터는 받은 next 를 넣는다 */
export const readLive = (id: string, after: number, signal?: AbortSignal): Promise<TeamLiveAnswer> =>
  marketGet<TeamLiveAnswer>(`${PATH}/${encodeURIComponent(id)}`, { after }, signal).catch(orGone);

/** 끈다. 답은 결과 받기와 같고, 기다리던 주문은 체결되지 않은 것(unfilled)으로 온다 */
export const stopLive = (id: string, after: number, signal?: AbortSignal): Promise<TeamLiveAnswer> =>
  marketDelete<TeamLiveAnswer>(`${PATH}/${encodeURIComponent(id)}`, { after }, signal).catch(orGone);

// ---- 이어 붙이기 ----------------------------------------------------------------

/** 아직 받은 것이 없는 결과 */
export const emptyResult = (): TeamResult => ({
  ok: true, code: null, interval: null, return_pct: null, trade_count: null,
  plots: [], markers: [], hlines: [], signals: [], fills: [], unfilled: [], equity: [], errors: [],
});

/** 뒤에 붙이기만 하는 목록. 서버가 새 목록을 더해도 TeamResult 에 적으면 여기서 함께 붙는다 */
const APPENDED = ['markers', 'hlines', 'signals', 'fills', 'unfilled', 'trace'] as const;

/** 그 종목의 몇 번째 선인지 */
function placesOf(plots: TeamResult['plots']): string[] {
  const seen = new Map<string, number>();
  return plots.map((p) => {
    const code = p.code ?? '';
    const nth = seen.get(code) ?? 0;
    seen.set(code, nth + 1);
    return `${code} ${nth}`;
  });
}

/**
 * 갖고 있던 결과에 새로 받은 결과를 잇는다. 모두 이으면 한 번에 돌린 결과와 같다.
 * 선은 종목과 그 종목의 몇 번째 선인지로 찾아 점을 붙이고, 평가 금액은 같은 시각이 다시 오면 새 값으로 바꾼다.
 * 수익률과 거래 횟수는 새 값으로 바꾸고, 나머지 목록은 뒤에 붙인다.
 */
export function mergeLive(held: TeamResult, fresh: TeamResult): TeamResult {
  const out: Record<string, unknown> = {
    ...held, ok: fresh.ok, code: fresh.code, interval: fresh.interval ?? held.interval,
    return_pct: fresh.return_pct, trade_count: fresh.trade_count, errors: fresh.errors ?? [],
  };
  const both = [held, fresh] as unknown as Record<string, unknown[] | undefined>[];
  for (const name of APPENDED) {
    if (both.some((r) => r[name] !== undefined)) out[name] = both.flatMap((r) => r[name] ?? []);
  }

  const plots = held.plots.map((p) => ({ ...p }));
  const places = new Map(placesOf(plots).map((place, i) => [place, i]));
  placesOf(fresh.plots ?? []).forEach((place, i) => {
    const plot = fresh.plots[i]!;
    const at = places.get(place);
    if (at === undefined) places.set(place, plots.push({ ...plot }) - 1);
    else plots[at] = { ...plots[at]!, points: [...plots[at]!.points, ...plot.points] };
  });

  const equity = new Map((held.equity ?? []).map((point) => [point.bar_close_time, point]));
  for (const point of fresh.equity ?? []) equity.set(point.bar_close_time, point);

  return { ...(out as unknown as TeamResult), plots, equity: [...equity.values()] };
}
