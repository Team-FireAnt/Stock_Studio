import { api, ApiError, reasonOf } from "@/lib/api";
import { invalidate, setQueryData } from "@/lib/query";
import { createStore, readSaved, writeSaved, type Store } from "@/lib/store";
import type { Strategy } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { followSavedStrategy } from "@/strategy/live";

// 고치는 동안 초안을 브라우저에 남기고, 1초 뒤 서버에 저장한다. 다른 탭과 저장한 것을 서로 알린다(FE-STRAT-04).

export type SaveState = "saved" | "waiting" | "saving" | "failed" | "conflict";
export interface FileState {
  name: string;
  save: SaveState;
  problem: string | null;
  /** 다른 곳에서 고친 것. 어느 것을 남길지 고를 때까지 저장을 멈춘다. */
  theirs: Strategy | null;
}
export interface Draft { source: string; base: number }

const SAVE_AFTER = 1000;
const draftKey = (id: number) => `draft:${id}`;
export const readDraft = (id: number): Draft | null => readSaved<Draft | null>(draftKey(id), null);
export const dropDraft = (id: number): void => writeSaved(draftKey(id), undefined);

const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("stock-studio:strategies");

/** 목록과 다른 화면이 새 값을 보게 한다. */
export function adoptStrategy(strategy: Strategy): void {
  setQueryData<{ strategies: Strategy[] }>(KEYS.strategies, (now) => {
    if (!now) return now;
    const known = now.strategies.some((item) => item.id === strategy.id);
    return { strategies: known ? now.strategies.map((item) => (item.id === strategy.id ? strategy : item)) : [...now.strategies, strategy] };
  });
  followSavedStrategy(strategy);
}

export class StrategyFile {
  readonly id: number;
  readonly state: Store<FileState>;
  /** 다른 탭에서 저장한 것이 이 창에 고친 것이 없을 때 온다. */
  onReplace: (source: string) => void = () => {};
  private base: number;
  private savedSource: string;
  private source: string;
  private savedName: string;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private running: Promise<void> | null = null;
  private closed = false;
  private readonly listen: (event: MessageEvent<Strategy>) => void;

  constructor(strategy: Strategy) {
    this.id = strategy.id;
    this.base = strategy.updated;
    this.savedSource = strategy.source;
    this.savedName = strategy.name;
    this.source = strategy.source;
    this.state = createStore<FileState>({ name: strategy.name, save: "saved", problem: null, theirs: null });
    const draft = readDraft(strategy.id);
    if (draft && draft.source !== strategy.source) {
      this.source = draft.source;
      if (draft.base === strategy.updated) this.plan();
      else this.patch({ save: "conflict", theirs: strategy }); // 초안을 쓰던 사이에 다른 곳에서 고쳤다
    } else if (draft) {
      dropDraft(strategy.id);
    }
    this.listen = (event) => {
      if (event.data.id === this.id && !this.closed) this.receive(event.data);
    };
    channel?.addEventListener("message", this.listen);
  }

  /** 편집기가 처음에 보여 줄 코드. */
  get start(): string {
    return this.source;
  }
  get unsaved(): boolean {
    return this.source !== this.savedSource || this.state.get().name !== this.savedName;
  }

  private patch(change: Partial<FileState>): void {
    this.state.set((now) => ({ ...now, ...change }));
  }

  edit(source: string): void {
    if (source === this.source) return;
    this.source = source;
    writeSaved(draftKey(this.id), source === this.savedSource ? undefined : { source, base: this.base });
    if (this.state.get().save !== "conflict") this.plan();
  }

  rename(name: string): void {
    this.patch({ name });
    if (this.state.get().save !== "conflict") this.plan(0);
  }

  private plan(wait = SAVE_AFTER): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (!this.unsaved) {
      if (!this.running) this.patch({ save: "saved", problem: null });
      return;
    }
    this.patch({ save: "waiting", problem: null });
    this.timer = setTimeout(() => void this.save(), wait);
  }

  /** 기다리지 않고 지금 저장한다. 백테스트를 돌리거나 켜기 전에 부른다. 저장했으면 그 전략을 준다. */
  async flush(): Promise<Strategy | null> {
    if (this.running) await this.running;
    if (this.unsaved && this.state.get().save !== "conflict") await this.save();
    if (this.state.get().save !== "saved") return null;
    return { id: this.id, name: this.savedName, source: this.savedSource, created: 0, updated: this.base };
  }

  private save(): Promise<void> {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (this.running) return this.running;
    const source = this.source;
    const { name } = this.state.get();
    this.patch({ save: "saving" });
    this.running = api.put<Strategy>(`${KEYS.strategies}/${this.id}`, {
      ...(name !== this.savedName && { name }), ...(source !== this.savedSource && { source }), base_updated: this.base,
    }).then((saved) => {
      this.adopt(saved);
      adoptStrategy(saved);
      channel?.postMessage(saved);
      this.running = null;
      if (this.closed) return;
      this.patch({ save: "saved", problem: null });
      if (this.unsaved) this.plan(); // 저장하는 사이에 더 고쳤다
    }).catch((error: unknown) => {
      this.running = null;
      if (this.closed) return;
      const current = error instanceof ApiError && error.code === "conflict" ? (error.body.current as Strategy | undefined) : undefined;
      if (current) this.patch({ save: "conflict", theirs: current });
      else this.patch({ save: "failed", problem: reasonOf(error) });
    });
    return this.running;
  }

  private adopt(saved: Strategy): void {
    this.base = saved.updated;
    this.savedSource = saved.source;
    this.savedName = saved.name;
    writeSaved(draftKey(this.id), this.source === saved.source ? undefined : { source: this.source, base: saved.updated });
  }

  /** 다른 탭이 저장했다고 알렸거나, 서버에서 마지막 것을 읽었다. */
  receive(theirs: Strategy): void {
    if (theirs.updated <= this.base) return;
    if (this.unsaved || this.running) {
      if (theirs.source !== this.source) this.patch({ save: "conflict", theirs });
      else this.adopt(theirs);
      return;
    }
    this.take(theirs);
  }

  private take(theirs: Strategy): void {
    this.source = theirs.source;
    this.adopt(theirs);
    adoptStrategy(theirs);
    this.patch({ name: theirs.name, save: "saved", problem: null, theirs: null });
    this.onReplace(theirs.source);
  }

  /** 다른 곳에서도 고쳤을 때 무엇을 남길지. */
  resolve(keep: "mine" | "theirs"): void {
    const { theirs } = this.state.get();
    if (!theirs) return;
    if (keep === "theirs") return this.take(theirs);
    const mine = this.source;
    this.base = theirs.updated;
    this.savedSource = theirs.source;
    this.savedName = theirs.name;
    this.patch({ theirs: null });
    writeSaved(draftKey(this.id), { source: mine, base: this.base });
    this.plan(0);
  }

  retry(): void {
    this.plan(0);
  }

  /** 화면을 떠난다. 남은 것은 바로 저장하고, 못 하면 초안이 브라우저에 남는다. */
  close(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (this.unsaved && !this.running && this.state.get().save !== "conflict") void this.save();
    this.closed = true;
    channel?.removeEventListener("message", this.listen);
  }
}

export async function createStrategy(name: string, source: string): Promise<Strategy> {
  const strategy = await api.post<Strategy>(KEYS.strategies, { name, source });
  adoptStrategy(strategy);
  return strategy;
}

export async function copyStrategy(id: number): Promise<Strategy> {
  const strategy = await api.post<Strategy>(`${KEYS.strategies}/${id}/copy`);
  adoptStrategy(strategy);
  return strategy;
}

export async function deleteStrategy(id: number): Promise<void> {
  await api.delete(`${KEYS.strategies}/${id}`);
  dropDraft(id);
  setQueryData<{ strategies: Strategy[] }>(KEYS.strategies, (now) => now && { strategies: now.strategies.filter((item) => item.id !== id) });
  invalidate((key) => key.startsWith("/api/backtests"));
}
