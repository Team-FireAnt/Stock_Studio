import { createStore, useStore } from './store';

export type Theme = 'light' | 'dark';

const KEY = 'theme'; // index.html 이 첫 화면을 그리기 전에 같은 이름으로, 같은 규칙으로 읽는다
const root = document.documentElement;
const theme = createStore<Theme>(root.dataset.theme === 'dark' ? 'dark' : 'light');
// 가장 먼저 등록해서, 뒤에 등록한 캔버스가 불릴 때는 이미 새 색을 읽을 수 있다
theme.subscribe(() => {
  root.dataset.theme = theme.get();
});

/** 직접 고른 테마. 저장 공간이 막혀 있거나 모르는 이름이면 고른 적이 없는 것으로 본다 */
function chosen(): Theme | null {
  try {
    const saved = localStorage.getItem(KEY);
    return saved === 'light' || saved === 'dark' ? saved : null;
  } catch {
    return null;
  }
}

// 직접 고른 적이 없으면 컴퓨터 설정을 따라간다
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
  if (!chosen()) theme.set(e.matches ? 'dark' : 'light');
});

export function setTheme(next: Theme) {
  theme.set(next);
  try {
    localStorage.setItem(KEY, next);
  } catch (e) {
    console.warn('테마를 저장하지 못했습니다', e); // 이번 화면에서는 고른 대로 보인다
  }
}

/** [지금 테마, 바꾸는 함수] */
export const useTheme = (): [Theme, (next: Theme) => void] => [useStore(theme), setTheme];

/** 캔버스가 다시 그릴 때를 알려 준다. 불릴 때는 CSS 변수가 이미 새 테마의 값이다. 돌려준 함수를 부르면 그만 듣는다. */
export const onThemeChange = theme.subscribe;

/** 캔버스에서 쓸 색. token('--up') → "#cc2032" */
export const token = (name: `--${string}`) => getComputedStyle(root).getPropertyValue(name).trim();
