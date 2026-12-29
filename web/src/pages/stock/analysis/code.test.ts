import { expect, it } from 'vitest';
import { strategyName, strategySource } from './code';

const [leader, target] = [{ name: 'SK하이닉스' }, { name: '한미반도체' }];
const rule = { leader_pct: 4, follow_pct: 1.5, within_min: 20 };

it('기록을 센 규칙의 숫자가 그대로 코드에 들어간다', () => {
  const code = strategySource(leader, target, rule);
  expect(code).toContain('guard { stop_loss = 1.5% }');
  expect(code).toContain('on candle(1m) {');
  expect(code).toContain('trigger = rise[1] < 4% and rise >= 4%');
  expect(code).toContain('if trigger and position.shares == 0주 { buy(1주) }');
  expect(code).toContain('if position.return_pct >= 1.5% { sell(position.shares) }');
});

it('코드에는 종목을 적지 않고, 돌릴 때 고를 종목을 주석으로 알린다', () => {
  const code = strategySource(leader, target, rule);
  expect(code).toContain('// 돌릴 때 기준 종목은 SK하이닉스, 사고팔 종목은 한미반도체(으)로 고른다');
  expect(code).toContain('marker(trigger, "SK하이닉스 급등", "노랑")');
  expect(code).not.toContain('stock(');
});

it('종목명에 든 따옴표와 역슬래시는 코드를 깨지 않는다', () => {
  const odd = { name: '가"나\\다' };
  expect(strategySource(odd, target, rule)).toContain('marker(trigger, "가\\"나\\\\다 급등", "노랑")');
});

it('이미 있는 이름이면 번호를 붙인다', () => {
  const first = strategyName(leader, target, ['다른 전략']);
  expect(first).toBe('SK하이닉스 뒤따라 한미반도체 사기');
  expect(strategyName(leader, target, [first, `${first} 2`])).toBe(`${first} 3`);
});
