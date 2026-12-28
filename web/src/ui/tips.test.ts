import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Tips } from './tips';

let shown: string | null;
let tips: Tips<string>;

beforeEach(() => {
  vi.useFakeTimers();
  shown = null;
  tips = new Tips<string>({ show: (owner) => (shown = owner), hide: () => (shown = null) });
});
afterEach(() => vi.useRealTimers());
const pass = (ms: number) => vi.advanceTimersByTime(ms);

describe('마우스를 올리면', () => {
  it('조금 머물러야 뜨고, 벗어나면 사라진다', () => {
    tips.over('손익');
    pass(200);
    expect(shown).toBeNull();
    pass(200);
    expect(shown).toBe('손익');
    tips.over(null);
    pass(150);
    expect(shown).toBeNull();
  });

  it('벗어났다가 바로 돌아오면 그대로 떠 있다', () => {
    tips.over('손익');
    pass(400);
    tips.over(null);
    pass(50);
    tips.over('손익');
    pass(1_000);
    expect(shown).toBe('손익');
  });

  it('옆의 것으로 옮기면 바꿔 띄운다', () => {
    tips.over('손익');
    pass(400);
    tips.over('손익비');
    expect(shown).toBeNull();
    pass(400);
    expect(shown).toBe('손익비');
  });
});

describe('누르면', () => {
  it('기다리지 않고 뜨고, 다시 누르면 닫힌다', () => {
    tips.press('손익');
    expect(shown).toBe('손익');
    tips.press('손익');
    expect(shown).toBeNull();
    tips.press('손익');
    expect(shown).toBe('손익');
  });

  it('마우스로 이미 띄운 설명은 닫지 않고 붙들어 둔다', () => {
    tips.over('손익');
    pass(400);
    tips.press('손익');
    tips.over(null);
    pass(1_000);
    expect(shown).toBe('손익');
  });

  it('뜨기를 기다리는 중이었어도 하나만 뜬다', () => {
    tips.over('손익');
    pass(100);
    tips.press('손익');
    tips.press('손익');
    pass(1_000);
    expect(shown).toBeNull();
  });

  it('눌러서 닫은 뒤 마우스가 그 위에서 조금 움직여도 다시 뜨지 않는다', () => {
    tips.over('손익');
    tips.press('손익');
    tips.press('손익');
    tips.over('손익');
    pass(1_000);
    expect(shown).toBeNull();
    tips.over(null);
    pass(200);
    tips.over('손익');
    pass(400);
    expect(shown).toBe('손익');
  });

  it('붙들어 둔 동안에는 마우스가 다른 것 위를 지나가도 바뀌지 않는다', () => {
    tips.press('손익');
    tips.over('손익비');
    pass(1_000);
    expect(shown).toBe('손익');
    tips.press('손익비');
    expect(shown).toBe('손익비');
  });
});

it('초점으로 띄운 설명은 Enter 를 눌러도 남고, 닫으면 바로 사라진다', () => {
  tips.focus('손익');
  pass(400);
  tips.press('손익');
  expect(shown).toBe('손익');
  tips.close();
  pass(1_000);
  expect(shown).toBeNull();
  expect(tips.owner).toBeNull();
});
