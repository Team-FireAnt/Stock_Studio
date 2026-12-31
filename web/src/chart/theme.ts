import { token } from '../state/theme';
import type { ColorName } from './studies';

/** 캔버스는 CSS 변수를 모르므로 tokens.css 의 값을 읽어 둔다. 색 값은 여기에도 적지 않는다. */
const TOKENS = {
  bg: '--chart-bg', grid: '--chart-grid', axis: '--chart-axis', cross: '--chart-cross', label: '--chart-label', labelText: '--chart-label-text', result: '--chart-result',
  line: '--line-strong', text: '--text', text2: '--text-2', ink: '--ink', onInk: '--on-ink', up: '--up', down: '--down', flat: '--flat', font: '--font',
} as const;
const COLORS: ColorName[] = ['red', 'blue', 'green', 'orange', 'yellow', 'purple', 'pink', 'teal', 'gray'];

export type Theme = Record<keyof typeof TOKENS, string> & { colors: Record<ColorName, string> };

export const readTheme = (): Theme => ({
  ...(Object.fromEntries(Object.entries(TOKENS).map(([key, name]) => [key, token(name)])) as Record<keyof typeof TOKENS, string>),
  colors: Object.fromEntries(COLORS.map((c) => [c, token(`--c-${c}`)])) as Record<ColorName, string>,
});
