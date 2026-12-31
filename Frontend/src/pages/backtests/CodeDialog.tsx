import { useState } from "react";
import { useNavigate } from "react-router";
import { CodeView } from "@/alchemy/CodePane";
import { DiffView } from "@/alchemy/DiffView";
import { Dialog, Segmented } from "@/components/ui";
import { reasonOf } from "@/lib/api";
import { momentLabel } from "@/lib/clock";
import { quoted } from "@/lib/hangul";
import { showToast } from "@/lib/toast";
import type { Backtest, Strategy } from "@/lib/types";
import { createStrategy } from "@/pages/strategies/StrategyFile";

/** 그때 돌린 코드(FE-BT-19). 지금의 코드와 다르면 다른 줄을 보여 준다. */
export function CodeDialog({ backtest, strategy, onClose }: { backtest: Backtest; strategy: Strategy | null; onClose: () => void }) {
  const { source } = backtest.request;
  const changed = strategy !== null && strategy.source !== source;
  const [view, setView] = useState<"then" | "diff">("then");
  const restore = useRestoreCode(backtest);
  return (
    <Dialog
      title="이 결과를 낸 코드" width={840} onClose={onClose}
      foot={<>
        <span className="muted small-text grow">{strategy === null ? "이 전략은 지웠어요. 코드는 결과에 남아 있어요." : changed ? "그 뒤에 전략의 코드를 고쳤어요." : "지금 전략의 코드와 같아요."}</span>
        {(strategy === null || changed) && <button type="button" className="button" onClick={() => void restore()}>이 코드로 새 전략 만들기</button>}
      </>}
    >
      <div className="row code-dialog-head">
        <p className="muted grow">{backtest.name} · {momentLabel(backtest.created)}에 돌렸어요</p>
        {changed && <Segmented label="코드를 보는 방법" value={view} onChange={setView} options={[{ value: "then", label: "그때 코드" }, { value: "diff", label: "지금과 다른 줄" }]} />}
      </div>
      {view === "diff" && strategy ? <DiffView before={source} after={strategy.source} whole label="그때의 코드에서 지금의 코드로 바뀐 줄" /> : <CodeView source={source} className="boxed tall" />}
    </Dialog>
  );
}

/** 그때의 코드로 새 전략을 만들고 연다(FE-DBG-09). */
export function useRestoreCode(backtest: Backtest): () => Promise<void> {
  const navigate = useNavigate();
  return async () => {
    try {
      const made = await createStrategy(`${backtest.name.slice(0, 48)} 그때 코드`, backtest.request.source);
      showToast(`${quoted(made.name, "을", "를")} 만들었어요.`, "good");
      void navigate(`/strategies/${made.id}`);
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
}
