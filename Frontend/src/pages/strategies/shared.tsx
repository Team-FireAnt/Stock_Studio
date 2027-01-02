import { useState } from "react";
import { useNavigate } from "react-router";
import { Link } from "@/components/link";
import { CodeView } from "@/alchemy/CodePane";
import { EMPTY_STRATEGY } from "@/alchemy/words";
import { Icon } from "@/components/Icon";
import { classes, confirmAction, Dialog, Popover, PopoverButton, Problem, Segmented, Skeleton } from "@/components/ui";
import { api, reasonOf } from "@/lib/api";
import { quoted } from "@/lib/hangul";
import { useQuery } from "@/lib/query";
import { recentStocks } from "@/lib/settings";
import { createSavedStore, useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { RankingAnswer, Strategy, StrategyExample } from "@/lib/types";
import { isChartOn, isTradeOn, useChartStrategies, useLive, useStrategies } from "@/strategy/live";
import { OnOff, StrategyAbout } from "@/strategy/OnOff";
import { RunDialog } from "@/strategy/RunDialog";
import { adoptStrategy, copyStrategy, createStrategy, deleteStrategy } from "./StrategyFile";

export const NAME_LIMIT = 60; // FE-STRAT-03
export const lastStrategy = createSavedStore<number | null>("strategy:last", null);

/** 미리 보기와 공유한 차트 전략의 예시에 띄우는 종목. 고른 것이 없으면 최근에 본 종목, 그것도 없으면 거래대금이 가장 많은 종목이다. */
export const previewStock = createSavedStore<string | null>("strategy:stock", null);
export function usePreviewStock(): string | null {
  const picked = useStore(previewStock);
  const recent = useStore(recentStocks)[0] ?? null;
  const own = picked ?? recent;
  const top = useQuery<RankingAnswer>(own ? null : "/api/ranking?by=value&limit=5", () => api.get("/api/ranking", { by: "value", limit: 5 }), { fresh: 60_000 });
  return own ?? top.data?.rows[0]?.code ?? null;
}

export type StrategyView = "edit" | "live" | "share";

export function ViewTabs({ value, id }: { value: StrategyView; id: number | null }) {
  const navigate = useNavigate();
  const go = (next: StrategyView) => {
    const strategy = id ?? lastStrategy.get();
    if (next === "share") void navigate("/strategies/share");
    else void navigate(strategy ? `/strategies/${strategy}${next === "live" ? "/live" : ""}` : "/strategies");
  };
  return (
    <Segmented
      label="전략 화면" value={value} onChange={go}
      options={[{ value: "edit", label: "만들기" }, { value: "live", label: "실행 상황" }, { value: "share", label: "전략 공유" }]}
    />
  );
}

function freeName(name: string, strategies: Strategy[]): string {
  const used = new Set(strategies.map((strategy) => strategy.name));
  if (!used.has(name)) return name;
  let count = 2;
  while (used.has(`${name} ${count}`)) count += 1;
  return `${name} ${count}`;
}

/** 빈 전략이나 예제에서 시작한다(FE-STRAT-02). */
export function NewStrategyList({ onDone }: { onDone?: () => void }) {
  const navigate = useNavigate();
  const { strategies } = useStrategies();
  const examples = useQuery<{ examples: StrategyExample[] }>("/api/strategies/examples", () => api.get("/api/strategies/examples"), { fresh: 600_000 });
  const [busy, setBusy] = useState(false);
  const [seen, setSeen] = useState<StrategyExample | null>(null);
  const start = async (name: string, source: string) => {
    setBusy(true);
    try {
      const strategy = await createStrategy(freeName(name, strategies), source);
      onDone?.();
      void navigate(`/strategies/${strategy.id}`);
    } catch (error) {
      showToast(reasonOf(error), "bad");
      setBusy(false);
    }
  };
  return (
    <div className="new-strategy">
      <button type="button" className="menu-item" disabled={busy} onClick={() => void start("새 전략", EMPTY_STRATEGY)}><Icon name="plus" size={18} /> 빈 전략</button>
      <hr />
      {examples.error !== null && !examples.data && <Problem error={examples.error} onRetry={() => void examples.reload()} title="예제를 읽지 못했어요" />}
      {!examples.data && examples.error === null && <Skeleton rows={6} height={28} />}
      {examples.data?.examples.map((example) => (
        <div key={example.id} className="example-row">
          <button type="button" className="menu-item" disabled={busy} onClick={() => void start(example.name, example.source)}>
            <span>{example.name}</span>
            <small>{example.description}</small>
          </button>
          <button type="button" className="icon-button" aria-label={`${example.name} 코드 보기`} title="코드 보기" onClick={() => setSeen(example)}><Icon name="code" size={17} /></button>
        </div>
      ))}
      <p className="menu-note">예제는 언어를 익히라고 써 둔 것이에요. 추천하는 매매가 아니에요.</p>
      {seen && (
        <Dialog
          title={seen.name} onClose={() => setSeen(null)} width={640}
          foot={<button type="button" className="button primary" disabled={busy} onClick={() => { setSeen(null); void start(seen.name, seen.source); }}>이 예제로 시작하기</button>}
        >
          <p className="soft">{seen.description}</p>
          <CodeView source={seen.source} className="boxed" />
        </Dialog>
      )}
    </div>
  );
}

/** "내 전략" 단추와, 누르면 뜨는 목록. */
export function StrategyListButton({ current }: { current: number | null }) {
  const { strategies, query } = useStrategies();
  const [running, setRunning] = useState<Strategy | null>(null);
  return (
    <>
      <PopoverButton label="내 전략 목록" buttonClass="button" className="strategy-popover" width={320} button={<><Icon name="list" size={18} /> 내 전략</>}>
        {(close) => (
          <>
            <div className="menu-head"><h2>내 전략</h2><NewButton onDone={close} /></div>
            <ul className="my-strategies">
              {query.error !== null && strategies.length === 0 && <Problem error={query.error} onRetry={() => void query.reload()} />}
              {query.data && strategies.length === 0 && <li className="empty"><strong>아직 전략이 없어요</strong><span>새 전략을 눌러 시작해 보세요.</span></li>}
              {strategies.map((strategy) => <ListRow key={strategy.id} strategy={strategy} active={strategy.id === current} close={close} onRun={setRunning} />)}
            </ul>
            <p className="menu-note">차트 전략은 차트에 그리기만 하고, 매매 전략은 서버에서 돌아 주문을 내요.</p>
          </>
        )}
      </PopoverButton>
      {running && <RunDialog strategy={running} onClose={() => setRunning(null)} />}
    </>
  );
}

function NewButton({ onDone }: { onDone: () => void }) {
  return (
    <PopoverButton label="새 전략" className="menu new-menu" width={520} button={<><Icon name="plus" size={16} /> 새 전략</>}>
      {(close) => <NewStrategyList onDone={() => { close(); onDone(); }} />}
    </PopoverButton>
  );
}

function ListRow({ strategy, active, close, onRun }: { strategy: Strategy; active: boolean; close: () => void; onRun: (strategy: Strategy) => void }) {
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  return (
    <li className={classes(active && "active")}>
      <div className="row">
        <Link to={`/strategies/${strategy.id}`} className="grow ellipsis" aria-current={active || undefined} onClick={close}>{strategy.name}</Link>
        <button type="button" className="icon-button" aria-label={`${strategy.name}의 할 일`} aria-expanded={menu !== null} onClick={(event) => setMenu(menu ? null : event.currentTarget)}><Icon name="more" size={18} /></button>
      </div>
      <div className="row"><OnOff strategy={strategy} onRun={(item) => { close(); onRun(item); }} /><StrategyAbout source={strategy.source} /></div>
      {menu && (
        <Popover anchor={menu} onClose={() => setMenu(null)} align="right" className="menu" label={`${strategy.name}의 할 일`}>
          <StrategyActions strategy={strategy} onDone={() => { setMenu(null); close(); }} />
        </Popover>
      )}
    </li>
  );
}

export function StrategyActions({ strategy, onDone, onRename }: { strategy: Strategy; onDone: () => void; onRename?: () => void }) {
  const navigate = useNavigate();
  const { on } = useLive();
  const charts = useChartStrategies();
  const [renaming, setRenaming] = useState(false);
  const running = on?.request.strategy_id === strategy.id || charts.some((item) => item.id === strategy.id);
  const copy = async () => {
    onDone();
    try {
      const made = await copyStrategy(strategy.id);
      showToast(`${quoted(made.name, "을", "를")} 만들었어요.`, "good");
      void navigate(`/strategies/${made.id}`);
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
  const remove = async () => {
    onDone();
    if (await removeStrategy(strategy)) void navigate("/strategies", { replace: true });
  };
  return (
    <>
      <button type="button" className="menu-item" onClick={() => { if (onRename) { onDone(); onRename(); } else setRenaming(true); }}><Icon name="pencil" size={17} /> 이름 바꾸기</button>
      <button type="button" className="menu-item" onClick={() => void copy()}><Icon name="copy" size={17} /> 복제</button>
      <button type="button" className="menu-item" onClick={() => { onDone(); void navigate(`/strategies/${strategy.id}/share`); }}><Icon name="share" size={17} /> 공유</button>
      <button type="button" className="menu-item danger" disabled={running} title={running ? "켜져 있는 전략은 지우지 못해요. 먼저 꺼 주세요." : undefined} onClick={() => void remove()}><Icon name="trash" size={17} /> 지우기</button>
      {renaming && <RenameDialog strategy={strategy} onClose={() => { setRenaming(false); onDone(); }} />}
    </>
  );
}

/** 확인을 받고 지운다. 지웠으면 true. */
export async function removeStrategy(strategy: Strategy): Promise<boolean> {
  if (isTradeOn(strategy.id) || isChartOn(strategy.id)) {
    showToast("켜져 있는 전략은 지우지 못해요. 먼저 꺼 주세요.", "warn");
    return false;
  }
  const yes = await confirmAction({
    title: `${quoted(strategy.name, "을", "를")} 지울까요?`, yes: "지우기", danger: true,
    body: "되돌릴 수 없어요. 이 전략으로 돌린 백테스트와 주문 기록은 그대로 남아요.",
  });
  if (!yes) return false;
  try {
    await deleteStrategy(strategy.id);
    if (lastStrategy.get() === strategy.id) lastStrategy.set(null);
    showToast(`${quoted(strategy.name, "을", "를")} 지웠어요.`);
    return true;
  } catch (error) {
    showToast(reasonOf(error), "bad");
    return false;
  }
}

export function RenameDialog({ strategy, onClose }: { strategy: Strategy; onClose: () => void }) {
  const [name, setName] = useState(strategy.name);
  const save = async () => {
    const next = name.trim();
    if (!next || next === strategy.name) return onClose();
    try {
      adoptStrategy(await api.put<Strategy>(`/api/strategies/${strategy.id}`, { name: next, base_updated: strategy.updated }));
      onClose();
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
  return (
    <Dialog title="전략 이름 바꾸기" width={420} onClose={onClose} foot={<button type="button" className="button primary" disabled={!name.trim()} onClick={() => void save()}>바꾸기</button>}>
      <input className="input" autoFocus aria-label="전략 이름" maxLength={NAME_LIMIT} value={name} onChange={(event) => setName(event.target.value)} onKeyDown={(event) => event.key === "Enter" && !event.nativeEvent.isComposing && void save()} />
    </Dialog>
  );
}
