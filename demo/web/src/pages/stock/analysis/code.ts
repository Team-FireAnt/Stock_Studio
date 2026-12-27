import type { StockRef } from '../../../api/types';
import { quoted } from '../../../editor/chips';
import type { Rule } from './view';

/** 한 번에 사는 양. 비싸서 이 금액으로 한 주도 못 사는 종목은 한 주만 산다 */
export const AMOUNTS = ['1000000KRW', '1shares'] as const;

type Named = Pick<StockRef, 'name'>;

/** 같은 관계로 여러 번 만들면 뒤에 번호를 붙인다 */
export function strategyName(leader: Named, target: Named, taken: readonly string[]): string {
  const name = `${leader.name} 뒤따라 ${target.name} 사기`;
  let n = 1;
  while (taken.includes(n === 1 ? name : `${name} ${n}`)) n++;
  return n === 1 ? name : `${name} ${n}`;
}

/**
 * 과거 기록을 셀 때 쓴 규칙을 그대로 옮긴 전략. 기록에서 센 "뒤따라 오른 폭"은 익절로, "지켜본 시간"은 가장 오래 갖고 있는
 * 시간으로 쓴다. 그래야 백테스트 결과를 기록과 견줄 수 있다. 손절은 익절과 같은 폭으로 시작한다.
 */
export function strategySource(name: string, leader: Named, target: Named, rule: Rule, amount: string): string {
  const { leader_pct, follow_pct, within_min } = rule;
  return `// 종목 분석에서 본 기록을 전략으로 옮겼다. 앞 종목이 전날보다 ${leader_pct}% 넘게 오르면 뒤 종목을 산다
strategy ${quoted(name)}

leader = stock(${quoted(leader.name)})   // 조건을 보는 앞 종목
target = stock(${quoted(target.name)})   // 사고파는 뒤 종목

on bar_close(1m) {
    // 앞 종목의 등락률이 ${leader_pct}%를 막 넘은 봉
    trigger = crosses_above(leader.change_from_prev_close_pct, ${leader_pct}%)

    if trigger and not holding(target) {
        buy(target, ${amount}, max_slip=0.5%)
    }
    take_profit(target, ${follow_pct}%)
    stop_loss(target, ${follow_pct}%)
    max_hold(target, ${within_min}m)   // ${within_min}분이 지나면 판다

    highlight(trigger, color=yellow, name=${quoted(`${leader.name} 급등`)})
}
`;
}
