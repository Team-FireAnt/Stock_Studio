// @ts-ignore 화면 코드에는 node 의 타입을 넣지 않는다. vitest 는 css 를 import 하면 빈 글자를 준다
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const css: string = readFileSync(new URL('./tokens.css', import.meta.url), 'utf8');

/** 두 테마의 색 이름과 값. 어두운 테마는 바뀌는 것만 다시 적는다 */
const read = (block: string) => Object.fromEntries([...block.matchAll(/(--[\w-]+):\s*(#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]]));
const [light = '', dark = ''] = css.split(":root[data-theme='dark']");
const themes = { 밝은: read(light), 어두운: { ...read(light), ...read(dark) } };

function luminance(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a: string, b: string) {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** 작은 글자로도 쓰는 색 */
const INKS = ['--text', '--text-2', '--text-3', '--flat'];
const SURFACES = ['--bg', '--surface', '--surface-2', '--surface-3'];

describe.each(Object.entries(themes))('%s 테마의 글자', (_, colors) => {
  it.each(INKS.flatMap((ink) => SURFACES.map((surface) => [ink, surface])))('%s 는 %s 위에서 4.5:1 을 넘는다', (ink, surface) => {
    expect(contrast(colors[ink!]!, colors[surface!]!)).toBeGreaterThanOrEqual(4.5);
  });
});

describe.each(Object.entries(themes))('%s 테마의 입력 칸', (_, colors) => {
  it.each(['--bg', '--surface', '--surface-2'])('테두리가 %s 위에서 3:1 을 넘는다', (surface) => {
    expect(contrast(colors['--edge']!, colors[surface]!)).toBeGreaterThanOrEqual(3);
  });
});

/** 색 위에 옅게 칠한 색. 호가창은 매도와 매수의 바탕을 이렇게 칠한다 */
const tinted = (tint: string, percent: number, under: string) =>
  '#' + [1, 3, 5].map((i) => {
    const [top, base] = [tint, under].map((hex) => parseInt(hex.slice(i, i + 2), 16)) as [number, number];
    return Math.round((top * percent + base * (100 - percent)) / 100).toString(16).padStart(2, '0');
  }).join('');
const book: string = readFileSync(new URL('../parts/OrderBook.module.css', import.meta.url), 'utf8');
const [row = 0, bar = 0] = [...book.matchAll(/color-mix\(in srgb, var\(--side\) (\d+)%/g)].map((m) => Number(m[1]));
const hover = Number(/color-mix\(in srgb, var\(--text\) (\d+)%/.exec(book)?.[1]);

describe.each(Object.entries(themes))('%s 테마의 호가창', (_, colors) => {
  it.each(['--down', '--up'])('%s 바탕의 글자가 마우스를 올린 줄에서도 4.5:1 을, 막대 위의 잔량은 3:1 을 넘는다', (side) => {
    expect([row, bar, hover]).toEqual([5, 20, 6]);
    const line = tinted(colors[side]!, row, colors['--surface']!);
    for (const ground of [line, tinted(colors['--text']!, hover, line)]) {
      // --text-3 는 스크롤했을 때 그 위에 놓이는 "고가", "저가" 다
      for (const ink of ['--up', '--down', '--flat', '--text-2', '--text-3']) expect(contrast(colors[ink]!, ground)).toBeGreaterThanOrEqual(4.5);
      // 막대 위의 잔량. 막대와 같은 색으로 적어서 4.5:1 에는 못 미친다
      expect(contrast(colors[side]!, tinted(colors[side]!, bar, ground))).toBeGreaterThanOrEqual(3);
    }
  });
});

describe.each(Object.entries(themes))('%s 테마의 전략 등', (_, colors) => {
  const pointed = SURFACES.map((s) => tinted(colors['--text']!, 7, colors[s]!)); // 마우스를 올린 버튼
  const grounds = [...SURFACES.map((s) => colors[s]!), ...pointed];
  it.each(['--lamp-on', '--lamp-hold', '--lamp-off'])('%s 가 놓이는 바탕마다 3:1 을 넘는다', (lamp) => {
    for (const ground of grounds) expect(contrast(colors[lamp]!, ground)).toBeGreaterThanOrEqual(3);
  });
  it('옆의 낱말이 4.5:1 을 넘는다', () => {
    for (const ground of grounds) expect(contrast(colors['--text-2']!, ground)).toBeGreaterThanOrEqual(4.5);
  });
});
