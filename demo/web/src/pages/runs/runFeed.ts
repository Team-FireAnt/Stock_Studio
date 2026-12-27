import { api, ApiError } from '../../api/client';
import { listen, onReconnect } from '../../api/live';
import type { Run, RunPatch } from '../../api/types';
import { catchUp, missed, viewOf, type RunView } from './merge';

export interface RunState {
  /** 처음 읽기 전에는 null */
  view: RunView | null;
  /** 마지막 읽기가 실패했다. 보던 것은 그대로 있지만 다시 읽기 전까지 바뀌지 않는다 */
  error: ApiError | null;
}

/**
 * 실행 하나를 따라간다. 먼저 채널을 듣고, 전부 읽고, 그 사이에 온 조각을 합친다.
 * 조각은 한 번만 오므로 놓쳤을 수 있을 때마다 전부 다시 읽는다. 되감았을 때, 다시 이어졌을 때, 사건의 번호를 건너뛰었을 때다.
 */
export class RunFeed {
  private state: RunState = { view: null, error: null };
  private reading: AbortController | null = null;
  /** 읽는 사이에 온 조각 */
  private waiting: RunPatch[] = [];
  /** 채널로 조각이 하나라도 왔는지. 그 전에 읽은 것은 구독보다 먼저 닿아, 그 사이의 조각이 빠졌을 수 있다 */
  private heard = false;
  private stop: (() => void) | null = null;
  private readonly readers = new Set<() => void>();

  constructor(readonly id: number) {}

  readonly get = () => this.state;

  readonly subscribe = (f: () => void) => {
    this.readers.add(f);
    this.stop ??= this.start();
    return () => {
      this.readers.delete(f);
      // 화면을 옮기면 곧바로 다시 듣는 일이 많아서, 조금 뒤에도 아무도 없을 때만 끊는다
      setTimeout(() => {
        if (this.readers.size) return;
        this.stop?.();
        this.stop = null;
      }, 1_000);
    };
  };

  get idle() {
    return this.stop === null;
  }

  private start(): () => void {
    const again = () => {
      this.heard = false;
      this.reload();
    };
    const offs = [listen(`run:${this.id}`, this.onPatch), onReconnect(again)];
    again();
    return () => {
      offs.forEach((off) => off());
      this.reading?.abort();
      this.reading = null;
    };
  }

  /** 전부 다시 읽는다. 보던 것은 새것이 올 때까지 그대로 둔다. */
  readonly reload = () => {
    this.reading?.abort();
    const turn = new AbortController();
    this.reading = turn;
    api.get<Run>(`/runs/${this.id}`, turn.signal).then(
      (run) => {
        if (this.reading !== turn) return;
        this.reading = null;
        const patches = this.waiting;
        this.waiting = [];
        this.publish({ view: catchUp(viewOf(run, this.state.view), patches), error: null });
      },
      (e: unknown) => {
        if (this.reading !== turn) return;
        this.reading = null;
        this.waiting = []; // 다음에 읽으면 그 안에 들어 있다
        this.publish({ view: this.state.view, error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
      },
    );
  };

  private readonly onPatch = (patch: RunPatch) => {
    const { view, error } = this.state;
    // 처음 온 조각이면 구독이 이제야 닿은 것이고, 되감았으면 그 전에 읽은 것은 모두 낡았다. 읽던 것도 버리고 다시 읽는다
    const stale = !this.heard || patch.reload === true;
    this.heard = true;
    if (!stale && !this.reading && !error && view && !missed(view.run, patch)) {
      this.publish({ view: catchUp(view, [patch]), error: null });
      return;
    }
    this.waiting = patch.reload ? [patch] : [...this.waiting, patch];
    if (stale || !this.reading) this.reload();
  };

  private publish(state: RunState) {
    this.state = state;
    this.readers.forEach((f) => f());
  }
}
