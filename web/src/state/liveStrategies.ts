import { useEffect } from 'react';
import { ApiError } from '../api/client';
import { trades } from '../api/compile';
import {
  emptyResult, LiveGone, LiveTaken, listLive, mergeLive, readLive, startLive, stopLive,
  type LiveKind, type LiveState, type TeamLiveAnswer, type TeamLiveRequest, type TeamLiveRow, type TeamPendingOrder,
} from '../api/liveStrategy';
import { epochOf } from '../api/market';
import type { TeamError, TeamResult } from '../api/strategyResult';
import type { Epoch } from '../api/types';
import { createStore, useStore, type Store } from './store';

/**
 * 시세 서버에 켜 둔 전략(#115). 매매 전략 하나와 차트 전략 하나까지다.
 * 전략은 끝난 1분봉마다 한 번 판단하므로 몇 초마다 새로 생긴 결과만 받아 잇는다. 켜져 있는 것이 없으면 묻지 않는다.
 * 서버에는 로그인이 없어서 다른 사람이 켠 것도 함께 보인다. 어느 전략을 켠 것인지는 켠 브라우저만 안다.
 */

/** 새 결과를 묻는 간격. 봉은 1분에 한 번 끝난다 */
export const POLL_MS = 3_000;

/** 켠 전략. 이 브라우저에 저장한 전략의 번호와 켤 때의 이름이다 */
export interface LiveOwner {
  id: number;
  name: string;
}

export interface LiveEntry {
  /** 서버가 준 번호 */
  id: string;
  kind: LiveKind;
  state: LiveState;
  /** 켠 시각 */
  started: Epoch;
  /** 돌다가 멈춘 까닭 */
  errors: TeamError[];
  /** 켤 때 보낸 값 */
  request: TeamLiveRequest;
  /** 이 브라우저에서 켰을 때만 안다 */
  owner: LiveOwner | null;
  /** 다음에 물을 자리 */
  next: number;
  /** 다음 봉에서 체결될 주문. 늘 지금 기다리는 것 전부다 */
  pending: TeamPendingOrder[];
  /** 켠 뒤로 받은 것을 모두 이은 결과 */
  result: TeamResult;
  /** 결과를 한 번이라도 받았는지 */
  read: boolean;
  /** 서버가 다시 켜져서 사라졌다. 받아 둔 결과만 남아 있다 */
  gone: boolean;
  /** 마지막으로 묻지 못한 까닭. 다음 차례에 다시 묻는다 */
  error: ApiError | null;
}

export interface LiveBoard {
  /** 서버에서 읽기 전에는 null */
  entries: readonly LiveEntry[] | null;
  /** 목록을 읽지 못한 까닭. 서버에 이 기능이 없으면 "아직 연결되지 않았어요"다 */
  error: ApiError | null;
}

/** 어느 전략을 켠 것인지 적어 두는 곳. 서버의 번호 → 전략 */
export interface Owners {
  read: () => Record<string, LiveOwner>;
  write: (owners: Record<string, LiveOwner>) => void;
}

const KEY = 'stock-studio.live.owners';
const savedOwners: Owners = {
  read() {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? '{}');
      return saved && typeof saved === 'object' && !Array.isArray(saved) ? (saved as Record<string, LiveOwner>) : {};
    } catch {
      return {};
    }
  },
  write(owners) {
    try {
      localStorage.setItem(KEY, JSON.stringify(owners));
    } catch {
      // 저장 공간이 막혀 있으면 새로 고친 뒤에 어느 전략인지 모를 뿐이다
    }
  },
};

const asError = (e: unknown) => (e instanceof ApiError ? e : new ApiError(e instanceof Error ? e.message : String(e), 0));
const ORDER: Record<LiveKind, number> = { trade: 0, chart: 1 };
const sorted = (entries: readonly LiveEntry[]) => entries.toSorted((a, b) => ORDER[a.kind] - ORDER[b.kind]);
/** 더 물어야 하는지. 켜져 있거나, 꺼졌어도 남은 결과를 아직 받지 않았다 */
const asks = (e: LiveEntry) => !e.gone && (e.state === 'on' || !e.read);

const requestOf = ({ source, codes, leader, cash, fee_pct, tax_pct }: TeamLiveRow): TeamLiveRequest => ({
  source, codes, leader: leader ?? null, cash, fee_pct, tax_pct,
});

export class LiveStrategies {
  readonly board: Store<LiveBoard> = createStore<LiveBoard>({ entries: null, error: null });
  private timer: ReturnType<typeof setInterval> | undefined;
  private queue: Promise<unknown> = Promise.resolve();
  private asking = false;
  private watchers = 0;

  constructor(
    private readonly owners: Owners = savedOwners,
    private readonly every = POLL_MS,
  ) {}

  /** 화면이 보는 동안 서버를 따라간다. 처음 보는 곳이 생기면 켜져 있는 것부터 읽는다 */
  readonly watch = (): (() => void) => {
    this.watchers += 1;
    if (this.watchers === 1) {
      void this.restore();
      if (typeof document !== 'undefined') document.addEventListener('visibilitychange', this.back);
    }
    return () => {
      this.watchers -= 1;
      if (this.watchers > 0) return;
      this.pause();
      if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', this.back);
    };
  };

  /** 다른 탭에 다녀왔으면 다시 맞춘다. 다른 곳에서 켜고 껐을 수 있다 */
  private readonly back = () => {
    if (document.visibilityState === 'visible') void this.restore();
  };

  /** 서버에 켜져 있는 것을 읽는다. 새로 고친 뒤나 다른 곳에서 켜고 껐을 때 맞춘다 */
  readonly restore = (): Promise<void> =>
    this.inLine(async () => {
      let rows: TeamLiveRow[];
      try {
        rows = await listLive();
      } catch (e) {
        this.board.set((now) => ({ ...now, error: asError(e) }));
        return;
      }
      const owners = this.owners.read();
      const held = this.board.get().entries ?? [];
      const listed = rows.map((row): LiveEntry => {
        const known = held.find((e) => e.id === row.id);
        return {
          ...(known ?? { next: 0, pending: [], result: emptyResult(), read: false, error: null }),
          id: row.id, kind: row.kind, state: row.state, started: epochOf(row.started_at), errors: row.errors ?? [],
          request: requestOf(row), owner: known?.owner ?? owners[row.id] ?? null, gone: false,
        };
      });
      // 목록에 없는 것은 서버가 다시 켜져서 사라진 것이다. 같은 종류를 새로 켠 것이 없을 때만 받아 둔 결과를 남긴다
      const lost = held
        .filter((e) => !rows.some((r) => r.id === e.id || r.kind === e.kind))
        .map((e): LiveEntry => ({ ...e, state: e.state === 'on' ? 'off' : e.state, pending: [], gone: true }));
      this.owners.write(Object.fromEntries(Object.entries(owners).filter(([id]) => rows.some((r) => r.id === id))));
      this.board.set({ entries: sorted([...listed, ...lost]), error: null });
      await this.ask();
    }).finally(this.keepTime);

  /** 켠다. 켜지 못하면 까닭을 던진다. 같은 종류가 이미 켜져 있으면 그것을 읽어 화면에 보여 준다 */
  start(request: TeamLiveRequest, owner: LiveOwner | null): Promise<LiveEntry> {
    const kind: LiveKind = trades(request.source) ? 'trade' : 'chart';
    return this.inLine(async () => {
      let id: string;
      try {
        id = await startLive(request, kind);
      } catch (e) {
        if (e instanceof LiveTaken) void this.restore();
        throw e;
      }
      if (owner) this.owners.write({ ...this.owners.read(), [id]: owner });
      const made: LiveEntry = {
        id, kind, state: 'on', started: Math.floor(Date.now() / 1_000), errors: [], request, owner,
        next: 0, pending: [], result: emptyResult(), read: false, gone: false, error: null,
      };
      this.board.set((now) => ({ entries: sorted([...(now.entries ?? []).filter((e) => e.kind !== kind), made]), error: null }));
      await this.ask();
      return this.find(id) ?? made;
    }).finally(this.keepTime);
  }

  /** 끈다. 기다리던 주문은 취소되고, 받은 결과는 같은 종류를 새로 켤 때까지 남는다 */
  stop(id: string): Promise<void> {
    return this.inLine(async () => {
      const entry = this.find(id);
      if (!entry || entry.gone) return;
      try {
        this.take(entry, await stopLive(id, entry.next));
      } catch (e) {
        if (!(e instanceof LiveGone)) throw e;
        this.lose(id);
      }
    }).finally(this.keepTime);
  }

  /** 받아 둔 결과만 남은 것을 화면에서 치운다 */
  forget(id: string) {
    this.board.set((now) => ({ ...now, entries: now.entries?.filter((e) => e.id !== id || asks(e)) ?? null }));
  }

  private find(id: string) {
    return this.board.get().entries?.find((e) => e.id === id);
  }

  private change(id: string, next: (entry: LiveEntry) => LiveEntry) {
    this.board.set((now) => ({ ...now, entries: now.entries?.map((e) => (e.id === id ? next(e) : e)) ?? null }));
  }

  private take(asked: LiveEntry, answer: TeamLiveAnswer) {
    this.change(asked.id, (e) =>
      e.next !== asked.next ? e : {
        ...e, state: answer.state, errors: answer.errors ?? [], next: answer.next, pending: answer.pending_orders ?? [],
        result: mergeLive(e.result, answer.result), read: true, error: null,
      });
  }

  private lose(id: string) {
    this.change(id, (e) => ({ ...e, state: e.state === 'on' ? 'off' : e.state, pending: [], gone: true, error: null }));
    const { [id]: _, ...rest } = this.owners.read();
    this.owners.write(rest);
  }

  /** 물어야 하는 것마다 새로 생긴 결과를 받아 잇는다 */
  private async ask() {
    for (const entry of (this.board.get().entries ?? []).filter(asks)) {
      try {
        this.take(entry, await readLive(entry.id, entry.next));
      } catch (e) {
        if (e instanceof LiveGone) this.lose(entry.id);
        else this.change(entry.id, (now) => ({ ...now, error: asError(e) }));
      }
    }
  }

  /** 한 번에 하나씩 한다. 끄는 답과 묻는 답이 엇갈리면 같은 결과를 두 번 잇게 된다 */
  private inLine<T>(job: () => Promise<T>): Promise<T> {
    const done = this.queue.then(job);
    this.queue = done.catch(() => {});
    return done;
  }

  private readonly tick = () => {
    if (this.asking) return; // 답이 간격보다 늦으면 이번 차례를 거른다
    this.asking = true;
    void this.inLine(() => this.ask()).finally(() => {
      this.asking = false;
      this.keepTime();
    });
  };

  /** 물을 것이 있고 보는 화면이 있을 때만 시계를 돌린다 */
  private readonly keepTime = () => {
    const needed = this.watchers > 0 && (this.board.get().entries ?? []).some(asks);
    if (needed && this.timer === undefined) this.timer = setInterval(this.tick, this.every);
    else if (!needed) this.pause();
  };

  private pause() {
    clearInterval(this.timer);
    this.timer = undefined;
  }
}

export const live = new LiveStrategies();

/** 켜 둔 전략을 본다. 보는 화면이 있는 동안만 서버에 묻는다 */
export function useLive(): LiveBoard {
  useEffect(() => live.watch(), []);
  return useStore(live.board);
}

/** 이 전략을 켠 것. 켠 적이 없거나 다른 브라우저에서 켰으면 undefined */
export const liveOf = (entries: LiveBoard['entries'], strategy: number) => entries?.find((e) => e.owner?.id === strategy);

/** 켜져 있는지 */
export const isOn = (entry: LiveEntry | undefined) => entry?.state === 'on' && !entry.gone;
