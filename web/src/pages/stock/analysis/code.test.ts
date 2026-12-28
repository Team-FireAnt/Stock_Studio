import { expect, it } from 'vitest';
import { strategyName, strategySource } from './code';

const [leader, target] = [{ name: 'SK하이닉스' }, { name: '한미반도체' }];
const rule = { leader_pct: 4, follow_pct: 1.5, within_min: 20 };

it('기록을 센 규칙의 숫자가 그대로 코드에 들어간다', () => {
  const code = strategySource('따라 사기', leader, target, rule, '1shares');
  expect(code).toContain('strategy "따라 사기"');
  expect(code).toContain('leader = stock("SK하이닉스")');
  expect(code).toContain('target = stock("한미반도체")');
  expect(code).toContain('crosses_above(leader.change_from_prev_close_pct, 4%)');
  expect(code).toContain('buy(target, 1shares, max_slip=0.5%)');
  expect(code).toContain('take_profit(target, 1.5%)');
  expect(code).toContain('stop_loss(target, 1.5%)');
  expect(code).toContain('max_hold(target, 20m)');
});

it('차트의 이름표에 코드의 이름 대신 앞 종목이 나온다', () => {
  expect(strategySource('따라 사기', leader, target, rule, '1shares'))
    .toContain('highlight(trigger, color=yellow, name="SK하이닉스 급등")');
});

it('종목명에 든 따옴표와 역슬래시는 코드를 깨지 않는다', () => {
  const odd = { name: '가"나\\다' };
  const code = strategySource(strategyName(odd, target, []), odd, odd, rule, '1shares');
  const written = '가\\"나\\\\다';
  expect(code).toContain(`strategy "${written} 뒤따라 한미반도체 사기"`);
  for (const name of ['leader', 'target']) expect(code).toContain(`${name} = stock("${written}")`);
  expect(code).toContain(`name="${written} 급등"`);
});

it('이미 있는 이름이면 번호를 붙인다', () => {
  const first = strategyName(leader, target, ['다른 전략']);
  expect(first).toBe('SK하이닉스 뒤따라 한미반도체 사기');
  expect(strategyName(leader, target, [first, `${first} 2`])).toBe(`${first} 3`);
});
