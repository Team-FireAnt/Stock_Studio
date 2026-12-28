import { expect, it } from 'vitest';
import { isStarter, starter } from './examples';

it('종목 화면에서 만든 첫 코드를 고쳤는지 안다. 이름에 붙은 번호는 고친 것이 아니다', () => {
  const made = starter('한미반도체');
  expect(isStarter(made, '한미반도체')).toBe(true);
  expect(isStarter(made.replace('한미반도체 전략', '한미반도체 전략 2'), '한미반도체')).toBe(true);
  expect(isStarter(made.replace('20)', '60)'), '한미반도체')).toBe(false);
  expect(isStarter(made, 'SK하이닉스')).toBe(false);
  expect(isStarter('', '한미반도체')).toBe(false);
});
