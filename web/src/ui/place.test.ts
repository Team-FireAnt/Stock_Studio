import { afterEach, describe, expect, it, vi } from 'vitest';
import { place, putBeside, type Box } from './place';

const view = { width: 1000, height: 800 };
const at = (left: number, top: number): Box => ({ left, top, width: 100, height: 40 });

describe('띄울 자리', () => {
  it('기준 바로 아래에서 왼쪽 끝, 가운데, 오른쪽 끝에 맞춘다', () => {
    const size = { width: 300, height: 200 };
    expect(place(at(400, 100), size, view, 'start')).toMatchObject({ left: 400, top: 146 });
    expect(place(at(400, 100), size, view, 'center')).toMatchObject({ left: 300, top: 146 });
    expect(place(at(400, 100), size, view, 'end')).toMatchObject({ left: 200, top: 146 });
  });
  it('화면 옆으로 나가지 않는다', () => {
    expect(place(at(900, 100), { width: 300, height: 50 }, view, 'start').left).toBe(692);
    expect(place(at(0, 100), { width: 300, height: 50 }, view, 'end').left).toBe(8);
  });
  it('아래가 좁고 위가 넓으면 위에 놓는다', () => {
    expect(place(at(400, 700), { width: 100, height: 200 }, view, 'start').top).toBe(494);
  });
  it('어느 쪽에도 다 들어가지 않으면 넓은 쪽에 놓고 높이를 줄인다', () => {
    const below = place(at(400, 100), { width: 100, height: 2000 }, view, 'start');
    expect(below).toEqual({ left: 400, top: 146, maxHeight: 646 });
    const above = place(at(400, 700), { width: 100, height: 2000 }, view, 'start');
    expect(above).toEqual({ left: 400, top: 8, maxHeight: 686 });
  });
});

describe('떠 있는 판 옮기기', () => {
  /** 내용이 content 만큼 길고, 클래스가 높이를 own 까지로 정한 판. 브라우저처럼 스크롤할 수 있는 만큼만 스크롤된다 */
  class Panel {
    style = { left: '', top: '', maxHeight: '' };
    private scrolled = 0;
    constructor(readonly content: number, readonly own = Infinity) {}
    get height() {
      return Math.min(this.content, this.style.maxHeight ? parseFloat(this.style.maxHeight) : this.own);
    }
    get scrollTop() {
      return (this.scrolled = Math.min(this.scrolled, this.content - this.height));
    }
    set scrollTop(v: number) {
      this.scrolled = Math.min(v, this.content - this.height);
    }
    getBoundingClientRect() {
      void this.scrollTop; // 재는 순간 자리가 다시 정해진다
      return { left: 0, top: 0, width: 300, height: this.height };
    }
  }
  const put = (panel: Panel) => putBeside({ getBoundingClientRect: () => at(400, 100) } as Element, panel as unknown as HTMLElement, 'start');

  afterEach(() => vi.unstubAllGlobals());
  const screen = () => {
    vi.stubGlobal('document', { documentElement: { clientWidth: view.width } });
    vi.stubGlobal('window', { innerHeight: view.height });
  };

  it('긴 판을 다시 놓아도 스크롤한 자리에 그대로 있다', () => {
    screen();
    const panel = new Panel(3_000);
    put(panel);
    expect(panel.height).toBe(646);
    panel.scrollTop = 1_200;
    put(panel);
    expect([panel.scrollTop, panel.height]).toEqual([1_200, 646]);
  });
  it('클래스가 정한 더 낮은 높이를 키우지 않는다', () => {
    screen();
    const panel = new Panel(3_000, 280);
    put(panel);
    put(panel);
    expect(panel.height).toBe(280);
  });
});
