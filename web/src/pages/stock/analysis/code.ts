import type { StockRef } from '../../../api/types';
import type { Rule } from './view';

type Named = Pick<StockRef, 'name'>;

/** 같은 관계로 여러 번 만들면 뒤에 번호를 붙인다 */
export function strategyName(leader: Named, target: Named, taken: readonly string[]): string {
  const name = `${leader.name} 뒤따라 ${target.name} 사기`;
  let n = 1;
  while (taken.includes(n === 1 ? name : `${name} ${n}`)) n++;
  return n === 1 ? name : `${name} ${n}`;
}

/** 따옴표 안에 넣을 수 있게 */
const inQuotes = (text: string) => text.replace(/[\\"]/g, '\\$&');

/**
 * 과거 기록을 셀 때 쓴 규칙을 옮긴 전략. 기록에서 센 "뒤따라 오른 폭"만큼 오르면 팔고, 같은 폭만큼 내리면 손절한다.
 * Alchemy 코드에는 종목을 적지 않는다. 돌릴 때 기준 종목으로 앞 종목을, 사고팔 종목으로 뒤 종목을 고른다.
 * "지켜본 시간"이 지나면 파는 규칙은 언어에 없어서 옮기지 못한다.
 */
export function strategySource(leader: Named, target: Named, rule: Rule): string {
  const { leader_pct, follow_pct } = rule;
  return `// 종목 분석에서 본 기록을 전략으로 옮겼다
// 돌릴 때 기준 종목은 ${leader.name}, 사고팔 종목은 ${target.name}(으)로 고른다
guard { stop_loss = ${follow_pct}% }

on candle(1m) {
    rise = leader.change_from_prev_close_pct
    // 기준 종목의 등락률이 ${leader_pct}%를 막 넘은 봉
    trigger = rise[1] < ${leader_pct}% and rise >= ${leader_pct}%
    marker(trigger, "${inQuotes(leader.name)} 급등", "노랑")

    if trigger and position.shares == 0주 { buy(1주) }
    if position.return_pct >= ${follow_pct}% { sell(position.shares) }
}
`;
}
