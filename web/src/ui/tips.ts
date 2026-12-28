const OPEN_MS = 350;
const CLOSE_MS = 100; // 설명 글로 마우스를 옮길 틈

interface Drawer<T> {
  show: (owner: T) => void;
  hide: () => void;
}

/**
 * 설명 하나를 언제 띄우고 언제 닫을지. 마우스를 올리거나 초점이 오면 조금 뒤에 뜨고 떠나면 닫힌다.
 * 누르면 바로 뜨고, 다시 누르거나 close 를 부를 때까지 남는다. 마우스가 없는 화면에서는 이 길뿐이다.
 */
export class Tips<T> {
  /** 지금 설명하거나 곧 설명할 것. 눌러서 닫은 것도 마우스가 떠날 때까지는 여기에 남는다 */
  owner: T | null = null;
  private state: 'waiting' | 'shown' | 'held' | 'closed' = 'closed';
  private timer: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly drawer: Drawer<T>) {}

  /** 마우스가 지금 무엇 위에 있는지 */
  over(next: T | null) {
    if (this.state === 'held') return;
    if (next === null) {
      if (this.owner !== null) this.after(CLOSE_MS, () => this.close());
    } else if (next !== this.owner) this.focus(next);
    else if (this.state === 'waiting') this.after(OPEN_MS, () => this.show('shown'));
    else this.stay();
  }

  /** 설명 글 위에 마우스가 있는 동안에는 닫지 않는다 */
  stay() {
    clearTimeout(this.timer);
  }

  /** 메뉴가 닫히며 초점이 돌아오는 순간에는 다른 것을 띄울 수 없어서, 초점도 조금 기다린다 */
  focus(next: T) {
    this.close();
    this.owner = next;
    this.state = 'waiting';
    this.after(OPEN_MS, () => this.show('shown'));
  }

  press(next: T) {
    if (next === this.owner && this.state === 'held') {
      this.close();
      this.owner = next;
      return;
    }
    if (next !== this.owner) this.close();
    this.owner = next;
    this.stay();
    this.show('held');
  }

  close() {
    clearTimeout(this.timer);
    this.drawer.hide();
    this.owner = null;
    this.state = 'closed';
  }

  private show(state: 'shown' | 'held') {
    this.state = state;
    this.drawer.show(this.owner!);
  }

  private after(ms: number, f: () => void) {
    clearTimeout(this.timer);
    this.timer = setTimeout(f, ms);
  }
}
