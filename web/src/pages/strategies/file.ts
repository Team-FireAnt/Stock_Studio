import { ApiError } from '../../api/client';
import type { Strategy } from '../../api/types';
import { createStore, type Store } from '../../state/store';
import { begin, change, redo, undo, type History } from './history';

export interface FileState extends History {
  /** 서버에 저장된 것으로 아는 코드. now 와 다르면 아직 저장하지 않은 것이 있다 */
  saved: string;
  saving: boolean;
  /** 마지막 저장이 실패한 까닭 */
  error: ApiError | null;
  /** 다른 곳에서 저장한 코드. 여기서 고친 것과 부딪쳐서, 고를 때까지 저장을 멈춘다 */
  theirs: string | null;
}

/** 저장하지 못한 채 화면을 닫아도 남는 것. base 는 고치기 시작한 코드다 */
export interface Draft {
  base: string;
  source: string;
}
export interface Drafts {
  read: (key: string) => Draft | null;
  /** null 이면 지운다 */
  write: (key: string, draft: Draft | null) => void;
}
export interface Remote {
  read: (id: number) => Promise<Strategy>;
  /** base 는 고치기 시작한 코드다. 서버의 코드가 그것과 다르면 쓰지 않고 409 로 거절한다 */
  write: (id: number, source: string, base: string) => Promise<Strategy>;
}

/**
 * 이 브라우저에 초안과 대화를 남기는 이름. 서버의 자료를 지우고 새로 시작하면 번호도 1부터 다시 매겨서, 번호만으로는
 * 예전 전략의 것이 새 전략에 나온다. 그래서 만든 때를 더한다.
 */
export const keyOf = ({ id, created }: Pick<Strategy, 'id' | 'created'>) => `${id}-${created}`;

/** 마지막으로 고친 뒤 이만큼 지나면 저장한다 */
const AUTOSAVE_MS = 1_000;

/**
 * 고치고 있는 전략 하나. 화면에서 사라져도 남아 있다가 저장을 마친다.
 *
 * 고칠 때마다 이 브라우저에 초안을 남기고, 1초 뒤에 서버에 저장한다. 서버의 코드가 고치기 시작한 때와 다르면 서버가
 * 거절한다. 다른 탭이나 다른 브라우저가 고친 것이므로 덮어쓰지 않고 theirs 에 두어 사용자에게 묻는다.
 */
export class StrategyFile {
  readonly id: number;
  readonly key: string;
  readonly state: Store<FileState>;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private queue: Promise<unknown> = Promise.resolve();

  constructor(
    row: Pick<Strategy, 'id' | 'created' | 'source'>,
    private readonly remote: Remote,
    private readonly drafts: Drafts,
    private readonly onSaved: (row: Strategy) => void,
  ) {
    const { source } = row;
    this.id = row.id;
    this.key = keyOf(row);
    const draft = drafts.read(this.key);
    const left = draft && draft.source !== source ? draft : null;
    this.state = createStore<FileState>({
      ...begin(left?.source ?? source),
      saved: left?.base ?? source,
      saving: false,
      error: null,
      theirs: left && left.base !== source ? source : null,
    });
    if (left) this.schedule();
    else if (draft) drafts.write(this.key, null); // 저장은 됐는데 초안을 지우기 전에 화면이 닫혔다
  }

  get source() {
    return this.state.get().now;
  }
  get dirty() {
    const { now, saved } = this.state.get();
    return now !== saved;
  }

  edit(next: string, typing = false) {
    this.step((h) => change(h, next, typing, Date.now()));
  }
  readonly undo = () => this.step(undo);
  readonly redo = () => this.step(redo);

  /** 서버에서 읽은 코드. 다른 곳에서 고쳤으면 받아들이고, 여기서도 고치고 있었으면 묻는다 */
  receive(source: string) {
    const { now, saved, saving, theirs } = this.state.get();
    if (saving) return; // 저장을 마칠 때 스스로 견준다
    if (source === saved || source === now) {
      if (source !== saved || theirs !== null) this.patch({ saved: source, theirs: null });
      if (theirs !== null && this.dirty) this.schedule(); // 부딪치던 것이 없어졌으니 멈췄던 저장을 잇는다
    } else if (now === saved) {
      this.patch({ ...change(this.state.get(), source, false, 0), saved: source });
    } else {
      this.patch({ theirs: source });
    }
    this.keep();
  }

  /** 지금 코드를 바로 저장한다. 저장하지 못했으면 false */
  readonly save = (): Promise<boolean> => {
    clearTimeout(this.timer);
    const done = this.queue.then(() => this.send());
    this.queue = done;
    return done;
  };

  /** 부딪쳤을 때 여기 것으로 덮어쓴다 */
  keepMine(): Promise<boolean> {
    const { theirs } = this.state.get();
    if (theirs !== null) this.patch({ saved: theirs, theirs: null });
    return this.save();
  }

  /** 부딪쳤을 때 저쪽 것을 연다. 여기서 고친 것은 되돌리기로 다시 꺼낼 수 있다 */
  takeTheirs() {
    const { theirs } = this.state.get();
    if (theirs === null) return;
    this.patch({ ...change(this.state.get(), theirs, false, 0), saved: theirs, theirs: null, error: null });
    this.keep();
  }

  /** 더 저장하지 않는다. 지운 전략을 되살리지 않게 한다 */
  close() {
    clearTimeout(this.timer);
  }

  private step(f: (h: History) => History) {
    const before = this.state.get();
    const after = f(before);
    if (after === before) return;
    this.patch(after);
    this.keep();
    if (this.dirty) this.schedule();
  }

  private patch(next: Partial<FileState>) {
    this.state.set((prev) => ({ ...prev, ...next }));
  }

  private keep() {
    const { now, saved } = this.state.get();
    this.drafts.write(this.key, now === saved ? null : { base: saved, source: now });
  }

  private schedule() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.save(), AUTOSAVE_MS);
  }

  private async send(): Promise<boolean> {
    const { now, saved, theirs } = this.state.get();
    if (theirs !== null) return false;
    if (now === saved) return true;
    this.patch({ saving: true, error: null });
    let row: Strategy;
    try {
      row = await this.remote.write(this.id, now, saved);
    } catch (e) {
      return this.refused(e instanceof ApiError ? e : new ApiError(String(e), 0));
    }
    this.patch({ saving: false, saved: now });
    this.keep(); // 저장하는 동안 더 고쳤으면 초안이 남고, 그때 맞춰 둔 때에 다시 저장한다
    this.onSaved(row);
    return true;
  }

  /** 저장하지 못했다. 다른 곳에서 고쳐서 거절당했으면 그 코드를 읽어 와서 묻는다 */
  private async refused(error: ApiError): Promise<boolean> {
    if (error.status !== 409) {
      this.patch({ saving: false, error });
      return false;
    }
    let there: Strategy;
    try {
      there = await this.remote.read(this.id);
    } catch (e) {
      this.patch({ saving: false, error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
      return false;
    }
    this.patch({ saving: false });
    this.receive(there.source);
    const { theirs } = this.state.get();
    if (theirs === null && this.dirty) this.schedule(); // 그사이 본래대로 돌아와 있었다
    return theirs === null && !this.dirty;
  }
}
