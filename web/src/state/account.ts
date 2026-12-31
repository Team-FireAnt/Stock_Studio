import { listen } from '../api/live';
import type { Account } from '../api/types';
import { shared } from './shared';

const account = shared<Account>('/account', (set) => listen('account', set));

/** 모의 계좌. 체결되거나 보유 종목의 가격이 바뀌면 저절로 바뀐다 */
export const useAccount = account.use;
export const reloadAccount = account.reload;
/** 주문이나 초기화의 응답으로 받은 계좌를 바로 보여 줄 때 쓴다 */
export const setAccount = account.set;
