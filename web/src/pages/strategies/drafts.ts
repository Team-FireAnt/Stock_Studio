import type { Draft, Drafts } from './file';

const PREFIX = 'stock-studio.strategy-draft.';

/**
 * 아직 서버에 저장하지 못한 코드를 이 브라우저에 남긴다. 탭마다 따로 남겨서, 같은 전략을 연 탭 둘이 서로의 것을
 * 덮거나 지우지 않는다. 처음 여는 탭은 닫힌 탭이 남긴 것을 넘겨받아 이어서 저장한다.
 */
export class SavedDrafts implements Drafts {
  /** 저장 공간이 막혀 있거나 가득 차서 마지막 것을 남기지 못했다 */
  lost = false;

  /** tab 은 탭마다 다르고 새로 고쳐도 그대로인 이름 */
  constructor(private readonly storage: () => Storage, private readonly tab: string) {}

  /** 이 탭이 남긴 것이 있는지 */
  has(key: string): boolean {
    return this.quietly(() => this.storage().getItem(this.own(key)) !== null) ?? false;
  }

  read(key: string): Draft | null {
    return this.quietly(() => {
      const storage = this.storage();
      const own = this.own(key);
      const left = storage.getItem(own) === null ? this.keysOf(key)[0] : undefined;
      if (left !== undefined) {
        storage.setItem(own, storage.getItem(left)!);
        storage.removeItem(left);
      }
      const value = JSON.parse(storage.getItem(own) ?? 'null') as Partial<Draft> | null;
      return typeof value?.base === 'string' && typeof value.source === 'string' ? (value as Draft) : null;
    });
  }

  write(key: string, draft: Draft | null) {
    try {
      if (draft) this.storage().setItem(this.own(key), JSON.stringify(draft));
      else this.storage().removeItem(this.own(key));
      this.lost = false;
    } catch (e) {
      console.warn('고친 코드를 이 브라우저에 남기지 못했습니다', e);
      this.lost = draft !== null;
    }
  }

  /** 지운 전략이다. 다른 탭이 남긴 것까지 치운다 */
  forget(key: string) {
    this.quietly(() => this.keysOf(key).forEach((name) => this.storage().removeItem(name)));
  }

  private own = (key: string) => `${PREFIX}${key}.${this.tab}`;

  private keysOf(key: string): string[] {
    const storage = this.storage();
    const all = Array.from({ length: storage.length }, (_, i) => storage.key(i) ?? '');
    return all.filter((name) => name.startsWith(`${PREFIX}${key}.`));
  }

  /** 저장 공간이 막혀 있거나 알아볼 수 없는 값이면 없는 것으로 본다. 그러면 서버에 있는 코드로 시작한다 */
  private quietly<T>(job: () => T): T | null {
    try {
      return job();
    } catch {
      return null;
    }
  }
}
