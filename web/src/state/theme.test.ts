import { beforeEach, describe, expect, it, vi } from 'vitest';
import html from '../../index.html?raw';

/** index.html 의 첫 화면 앞에 도는 코드 */
const early = /<script>([\s\S]*?)<\/script>/.exec(html)![1]!;

const root = { dataset: {} as { theme?: string } };
let system: (e: { matches: boolean }) => void;

/** saved 를 저장해 둔 브라우저에서 화면을 연다. 컴퓨터 설정은 어두운 테마다. blocked 면 저장 공간을 쓸 수 없다 */
async function open(saved: string | null, blocked = false) {
  const disk = new Map(saved === null ? [] : [['theme', saved]]);
  const guard = <T>(f: () => T) => {
    if (blocked) throw new DOMException('막힘', 'SecurityError');
    return f();
  };
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => guard(() => disk.get(k) ?? null),
    setItem: (k: string, v: string) => guard(() => disk.set(k, v)),
  });
  new Function(early)();
  const { setTheme } = await import('./theme');
  return { setTheme, disk };
}

beforeEach(() => {
  vi.resetModules();
  root.dataset = {};
  vi.stubGlobal('document', { documentElement: root });
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: (_: string, f: typeof system) => (system = f) }));
  vi.spyOn(console, 'warn').mockImplementation(() => {});
});

describe('테마', () => {
  it.each([[null, 'dark'], ['light', 'light'], ['dark', 'dark'], ['sepia', 'dark'], ['', 'dark'], ['{}', 'dark']])('저장된 값이 %j 이면 %s 로 연다', async (saved, shown) => {
    await open(saved);
    expect(root.dataset.theme).toBe(shown);
  });

  it('저장 공간이 막혀 있어도 버튼으로 바꿀 수 있고, 컴퓨터 설정도 따라간다', async () => {
    const { setTheme } = await open(null, true);
    expect(root.dataset.theme).toBe('dark');
    setTheme('light');
    expect(root.dataset.theme).toBe('light');
    system({ matches: true });
    expect(root.dataset.theme).toBe('dark');
  });

  it('직접 고른 뒤에는 컴퓨터 설정이 바뀌어도 그대로 둔다. 모르는 값은 고른 것으로 보지 않는다', async () => {
    const { setTheme, disk } = await open('sepia');
    system({ matches: false });
    expect(root.dataset.theme).toBe('light');
    setTheme('dark');
    system({ matches: false });
    expect([root.dataset.theme, disk.get('theme')]).toEqual(['dark', 'dark']);
  });
});
