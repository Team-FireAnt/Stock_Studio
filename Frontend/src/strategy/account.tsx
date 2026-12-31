import { useMemo } from "react";
import { api } from "@/lib/api";
import { useQuotes } from "@/lib/market-socket";
import { useQuery } from "@/lib/query";
import type { Account, Connection } from "@/lib/types";
import { useUser } from "@/lib/user";
import { KEYS } from "@/lib/user-socket";
import { reprice } from "./reprice";

// 지금 계좌가 모의인지 실제인지. 윗줄, 내 투자, 주문 창, 전략을 켜는 창이 함께 쓴다(FE-ACCT-04).

/** 30초마다 다시 읽는다. 체결과 취소는 실시간 알림으로 바로 온다. */
export function useAccount() {
  const user = useUser();
  return useQuery<Account>(user ? KEYS.account : null, () => api.get<Account>(KEYS.account), { fresh: 3_000, every: 30_000 });
}

/** 평가 금액과 손익이 1초마다 오는 가격을 따라 움직이는 계좌. 옆에 있는 현재가와 어긋나지 않게 한다. */
export function useLiveAccount() {
  const query = useAccount();
  const { data } = query;
  const quoteOf = useQuotes(useMemo(() => data?.holdings.map((holding) => holding.code) ?? [], [data]));
  return { ...query, data: data && reprice(data, quoteOf) };
}

export function useConnection() {
  const user = useUser();
  return useQuery<Connection>(user ? KEYS.connection : null, () => api.get<Connection>(KEYS.connection), { fresh: 30_000 });
}

export function brokerName(connection: Connection | undefined): string {
  if (!connection?.broker) return "";
  return connection.brokers.find((broker) => broker.id === connection.broker)?.name ?? connection.broker;
}

export function AccountBadge({ long }: { long?: boolean }) {
  const { data } = useConnection();
  if (!data) return null;
  if (data.kind === "real") {
    return <span className="account-badge real" title={`${brokerName(data)} 실제 계좌로 주문이 나가요`}>{long ? `실제 · ${brokerName(data)}` : "실제"}</span>;
  }
  return <span className="account-badge" title="가짜 돈으로 사고팔아요. 실제 주문은 나가지 않아요">{long ? "모의 계좌" : "모의"}</span>;
}
