import type { Account, Position } from '../../api/types';

/** 총 손익을 갖고 있는 주식의 것과 이미 판 것으로 나눈다. 모두 수수료와 세금을 뺀 값이라 더하면 총 손익과 같다 */
export function splitGain({ pnl, positions }: Pick<Account, 'pnl' | 'positions'>) {
  const held = positions.reduce((sum, p) => sum + p.pnl, 0);
  return { held, sold: pnl - held };
}

export interface Share {
  symbol: string;
  name: string;
  value: number;
  /** 계좌 전체에서 차지하는 비중(%). 거래 헌법의 한 종목 최대 비중과 같은 셈이다 */
  pct: number;
}

/** 종목마다 계좌에서 차지하는 비중. 큰 것부터. 같은 종목을 여러 전략이 샀으면 더한다 */
export function sharesOf({ equity, positions }: Pick<Account, 'equity' | 'positions'>): Share[] {
  const found = new Map<string, Share>();
  for (const { symbol, name, value } of positions) {
    const share = found.get(symbol) ?? { symbol, name, value: 0, pct: 0 };
    share.value += value;
    share.pct = equity > 0 ? (share.value / equity) * 100 : 0;
    found.set(symbol, share);
  }
  return [...found.values()].sort((a, b) => b.value - a.value);
}

/**
 * 이 가격에 quantity 주를 팔았을 때 받을 돈과 손익의 어림. 수수료와 세금의 비율은 서버가 준 평가 금액에서 거꾸로 구한다.
 * 서버처럼 직접 산 것부터, 그다음 먼저 산 것부터 판다(Demo 브랜치의 demo/server/app/engine/account.py 의 sellable).
 */
export function estimateSale(positions: readonly Position[], symbol: string, quantity: number, price: number) {
  const mine = positions
    .filter((p) => p.symbol === symbol)
    .sort((a, b) => Number(a.run_id !== null) - Number(b.run_id !== null) || a.opened_at - b.opened_at);
  const gross = mine.reduce((sum, p) => sum + p.price * p.quantity, 0);
  const net = mine.reduce((sum, p) => sum + p.value, 0);
  const received = gross > 0 ? Math.round((price * quantity * net) / gross) : 0;
  let left = quantity;
  let paid = 0;
  for (const p of mine) {
    const taken = Math.min(left, p.quantity);
    paid += ((p.value - p.pnl) * taken) / p.quantity;
    left -= taken;
  }
  return { received, costs: price * quantity - received, gain: received - Math.round(paid) };
}
