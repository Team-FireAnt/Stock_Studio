import type { Quote } from "@/lib/market-socket";
import type { Account } from "@/lib/types";

/**
 * 계좌를 읽은 뒤에 온 가격으로 평가를 고친다. 읽은 값에 가격이 움직인 만큼만 더하고 뺀다.
 * 수수료를 어떻게 세는지는 서버가 알고 있어서 처음부터 다시 셈하지 않는다.
 */
export function reprice(account: Account, quoteOf: (code: string) => Quote | undefined): Account {
  let moved = 0;
  const holdings = account.holdings.map((holding) => {
    const quote = quoteOf(holding.code);
    const { price, value, pnl } = holding;
    // 읽은 때보다 앞선 가격이면 서버가 이미 더 새 값으로 셈했다.
    if (!quote || quote.price === null || quote.t === null || quote.t <= account.t || price === null || value === null || quote.price === price) return holding;
    const change = (quote.price - price) * holding.shares;
    moved += change;
    const paid = pnl === null ? null : value - pnl;
    return { ...holding, price: quote.price, value: value + change, pnl: pnl === null ? null : pnl + change, pnl_pct: paid ? ((pnl! + change) / paid) * 100 : null };
  });
  if (moved === 0) return account;
  const add = (value: number | null) => (value === null ? null : value + moved);
  const total = add(account.total);
  return {
    ...account, total, stock_value: add(account.stock_value),
    pnl: { ...account.pnl, today: add(account.pnl.today), unrealized: add(account.pnl.unrealized) },
    holdings: holdings.map((holding) => ({ ...holding, weight_pct: total && holding.value !== null ? (holding.value / total) * 100 : holding.weight_pct })),
  };
}
