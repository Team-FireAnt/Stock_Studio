import type { Constitution } from '../../api/types';
import { num, share, won } from '../../format';

export type Rule = Constitution['rules'][number];

/** 규칙의 단위에 맞춘 값. 5000000 → "5,000,000원", 30 → "30%", 10 → "10분" */
export function amount({ unit }: Pick<Rule, 'unit'>, value: number): string {
  if (unit === '원') return won(value);
  return unit === '%' ? share(value, value % 1 ? 1 : 0) : `${num(value)}분`;
}

/** 값 뒤에 조사를 붙인다. "%"만 퍼센트로 읽어서 받침이 없다. (30%, "이/가") → "30%가" */
export function said(rule: Pick<Rule, 'unit'>, value: number, particle: '이/가' | '을/를' | '으로/로' | '이에요/예요'): string {
  const [closed, open] = particle.split('/');
  return amount(rule, value) + (rule.unit === '%' ? open : closed);
}

/** 다시 사지 않는 시간은 길수록, 나머지는 작을수록 엄격하다. 서버(Demo 브랜치의 demo/server/app/engine/constitution.py)의 loosens 와 같다 */
const looser = ({ id, value }: Rule, next: number) => (id === 'repeat_window_min' ? next < value : next > value);

/** 이 값으로 고치면 언제부터 적용되는지. same 은 지금 적용되는 값과 같다는 뜻이다 */
export function takesEffect(rule: Rule, next: number): 'same' | 'now' | 'later' {
  if (next === rule.value) return 'same';
  return looser(rule, next) ? 'later' : 'now';
}

/** 오늘 쓴 양이 한도의 얼마쯤인지. 여덟 할을 넘으면 warn, 닿으면 bad */
export function toneOf(used: number, limit: number): 'warn' | 'bad' | undefined {
  if (used < limit * 0.8) return undefined;
  return used >= limit ? 'bad' : 'warn';
}

/** 오늘 쓴 양을 적은 말. 셀 수 없는 규칙에는 없다 */
export const USED: Partial<Record<Rule['id'], string>> = {
  daily_buy_limit: '오늘 산 금액', daily_loss_limit: '오늘 잃은 금액', max_weight_pct: '지금 가장 큰 비중',
};

/** 엄격하게 고친 값이 이미 넘은 값일 때 저장하자마자 일어나는 일 */
const AT_ONCE: Partial<Record<Rule['id'], string>> = {
  daily_buy_limit: '오늘은 더 사지 않아요.',
  daily_loss_limit: '다음 거래일까지 새로 사지 않아요. 전략은 산 종목의 익절·손절만 지켜요.',
  max_weight_pct: '한도를 넘은 종목은 더 사지 않아요. 갖고 있는 것을 팔지는 않아요.',
};
export const atOnce = ({ id, used }: Rule, next: number) =>
  used !== null && used >= next ? (AT_ONCE[id] ?? null) : null;
