import { useMemo, useState } from "react";
import { Icon } from "@/components/Icon";
import { StockName } from "@/components/stock";
import { Dialog, NumberField, Problem } from "@/components/ui";
import { quoted } from "@/lib/hangul";
import { runSettings } from "@/lib/settings";
import { nameOf, useStocks } from "@/lib/stocks";
import type { Strategy } from "@/lib/types";
import { pickStock } from "@/shell/StockSearch";
import { brokerName, useAccount, useConnection } from "./account";
import { turnOnTrade, useLive } from "./live";
import { useCheckState } from "./useCheck";
import { won } from "@/lib/format";

export const RUN_CODES = 10; // FE-STRAT-10

/** "매매 전략 켜기" 창. 종목, 수수료, 세금만 정한다. 시작 금액은 받지 않는다(FE-RUN-14). */
export function RunDialog({ strategy, onClose, codes: first }: { strategy: Strategy; onClose: (started: boolean) => void; codes?: string[] }) {
  const saved = runSettings.get();
  const [codes, setCodes] = useState<string[]>(() => (first?.length ? first : saved.codes).slice(0, RUN_CODES));
  const [fee, setFee] = useState<number | null>(saved.fee);
  const [tax, setTax] = useState<number | null>(saved.tax);
  const [busy, setBusy] = useState(false);
  const stocks = useStocks(codes);
  const { on } = useLive();
  const { check, problem: checkProblem } = useCheckState(strategy.source);
  const { data: connection, error: connectionError, reload } = useConnection();
  const account = useAccount().data;
  const other = on && on.request.strategy_id !== strategy.id ? on : null;
  useStocks(useMemo(() => (check?.leader ? [check.leader.code] : []), [check]));

  const problem = useMemo(() => {
    if (other) return `매매 전략은 하나만 켤 수 있어요. 지금은 ${quoted(other.name, "이", "가")} 켜져 있어요. 먼저 꺼 주세요.`;
    if (on) return "이미 켜져 있는 전략이에요.";
    if (checkProblem) return checkProblem;
    if (check && !check.ok) return "코드에 틀린 곳이 있어서 켤 수 없어요.";
    if (check?.kind === "chart") return "차트에 그리기만 하는 전략이라 주문을 내지 않아요.";
    if (codes.length === 0) return "사고팔 종목을 하나 이상 골라 주세요.";
    if (fee === null || tax === null) return "수수료와 세금을 적어 주세요. 없으면 0이에요.";
    return null;
  }, [other, on, check, checkProblem, codes, fee, tax]);
  const waiting = !check || !connection; // 어느 계좌로 주문이 나가는지 알기 전에는 켜지 않는다(FE-ACCT-04)

  const add = async () => {
    const stock = await pickStock({ title: "사고팔 종목 고르기", action: "더하기", exclude: codes });
    if (stock) setCodes((now) => (now.includes(stock.code) || now.length >= RUN_CODES ? now : [...now, stock.code]));
  };
  const start = async () => {
    if (problem || waiting || fee === null || tax === null) return;
    setBusy(true);
    runSettings.set({ codes, fee, tax });
    const started = await turnOnTrade(strategy, { codes, fee_pct: fee, tax_pct: tax });
    setBusy(false);
    if (started) onClose(true);
  };

  return (
    <Dialog
      title="매매 전략 켜기" onClose={() => onClose(false)} width={520}
      foot={<>
        <button type="button" className="button" onClick={() => onClose(false)}>닫기</button>
        <button type="button" className="button primary" disabled={problem !== null || waiting || busy} onClick={() => void start()}>
          {!connection ? "켜기" : connection.kind === "real" ? "실제 계좌로 켜기" : "모의 계좌로 켜기"}
        </button>
      </>}
    >
      <div className="run-dialog">
        <p className="soft">
          <strong>{strategy.name}</strong>
          {check?.leader && <span className="muted"> · 기준 종목 {nameOf(check.leader.code)}</span>}
        </p>
        <div className="field">
          <span className="label">사고팔 종목 ({codes.length}/{RUN_CODES})</span>
          <ul className="run-codes">
            {codes.map((code) => (
              <li key={code}>
                <StockName code={code} name={stocks.get(code)?.name} market={stocks.get(code)?.market} size={28} />
                <button type="button" className="icon-button" aria-label={`${nameOf(code)} 빼기`} onClick={() => setCodes((now) => now.filter((item) => item !== code))}><Icon name="close" size={16} /></button>
              </li>
            ))}
          </ul>
          <button type="button" className="button small" disabled={codes.length >= RUN_CODES} onClick={() => void add()}><Icon name="plus" size={16} /> 종목 더하기</button>
        </div>
        <div className="run-costs">
          <div className="field">
            <span className="label">수수료 · 사고팔 때 각각</span>
            <NumberField label="수수료" value={fee} onChange={setFee} unit="%" digits={3} max={1} step={(value, direction) => Math.round(((value ?? 0) + direction * 0.005) * 1000) / 1000} />
          </div>
          <div className="field">
            <span className="label">세금 · 팔 때만</span>
            <NumberField label="세금" value={tax} onChange={setTax} unit="%" digits={3} max={1} step={(value, direction) => Math.round(((value ?? 0) + direction * 0.05) * 1000) / 1000} />
          </div>
        </div>
        {!connection && connectionError !== null && <Problem error={connectionError} onRetry={() => void reload()} title="어느 계좌로 주문이 나가는지 확인하지 못했어요" />}
        <p className="notice">
          {connection && (connection.kind === "real" ? `${brokerName(connection)} 실제 계좌로 주문이 나가요. ` : "모의 계좌의 가짜 돈으로 사고팔아요. ")}
          전략만의 돈을 따로 두지 않고 계좌의 돈을 써요{account ? `(지금 주문할 수 있는 돈 ${won(account.orderable_cash)})` : ""}. 한도는 코드의 주문 수량과 거래 헌법을 따라요.
        </p>
        {problem && <p className="notice warn">{problem}</p>}
      </div>
    </Dialog>
  );
}
