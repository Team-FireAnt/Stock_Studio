import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import type { CodeEditor } from "@/alchemy/CodeEditor";
import { CodePane } from "@/alchemy/CodePane";
import { offsetOf } from "@/alchemy/words";
import type { ChartEngine } from "@/chart/engine";
import { MarketChart } from "@/chart/MarketChart";
import type { TradeDot } from "@/chart/model";
import { resolveColor } from "@/chart/colors";
import { Icon } from "@/components/Icon";
import { classes, Empty, ResizeHandle, Segmented } from "@/components/ui";
import { momentLabel, shortDay } from "@/lib/clock";
import { number } from "@/lib/format";
import { filledOf } from "@/vm/run";
import { barLabel, MINUTE_INTERVALS } from "@/lib/intervals";
import { useTheme, type WidthClass } from "@/lib/settings";
import { nameOf, useStock } from "@/lib/stocks";
import { createSavedStore, useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import type { CheckResult, Interval, Strategy } from "@/lib/types";
import { pickStock } from "@/shell/StockSearch";
import { useConnection } from "@/strategy/account";
import { ConditionCards } from "@/strategy/ConditionCards";
import { turnOffChart, turnOffTrade, turnOnChart, useChartStrategies, useLive } from "@/strategy/live";
import { usePreview, type PreviewState } from "@/strategy/preview";
import { ChatPanel } from "./ChatPanel";
import { previewStock, usePreviewStock } from "./shared";

// 전략을 고치는 자리. 차트, 규칙(카드와 코드), 대화 칸으로 이뤄진다(FE-STRAT-01).

type RulesView = "cards" | "code" | "both";
type Kind = CheckResult["kind"];
interface Sizes { chart: number; chat: number; cards: number }
const DEFAULT_SIZES: Record<WidthClass, Sizes> = { wide: { chart: 52, chat: 336, cards: 50 }, middle: { chart: 50, chat: 280, cards: 46 }, narrow: { chart: 50, chat: 0, cards: 46 } };
const savedSizes = createSavedStore<Partial<Record<WidthClass, Sizes>>>("strategy:sizes", {});
export const panes = createSavedStore<{ chart: boolean; chat: boolean }>("strategy:panes", { chart: true, chat: true });
const rulesView = createSavedStore<RulesView>("strategy:rules", "both");
const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

export function Workspace({ strategy, editor, check, checkProblem, source, width, onRun, save }: {
  strategy: Strategy; editor: CodeEditor;
  /** 지금 코드의 검사 결과. 검사하는 동안에는 앞의 것이다. */
  check: CheckResult | null; source: string; width: WidthClass;
  /** 검사하는 프로그램을 불러오지 못한 까닭. */
  checkProblem: string | null;
  onRun: (strategy: Strategy) => void;
  /** 저장하고 저장한 전략을 준다. 못 하면 null. */
  save: () => Promise<Strategy | null>;
}) {
  const shown = useStore(panes);
  const sizes = useStore(savedSizes)[width] ?? DEFAULT_SIZES[width];
  const resize = (patch: (now: Sizes) => Partial<Sizes>) => savedSizes.set((all) => {
    const now = all[width] ?? DEFAULT_SIZES[width];
    return { ...all, [width]: { ...now, ...patch(now) } };
  });
  const grid = useRef<HTMLDivElement>(null);
  const code = usePreviewStock();
  // 틀린 곳이 있는 동안에는 마지막으로 통과한 코드의 것을 쓴다. 적는 사이에 차트의 주기나 단추의 이름이 오가지 않는다.
  const good = useRef<{ source: string; kind: Kind; interval: Interval | null } | null>(null);
  if (check?.ok) good.current = { source, kind: check.kind, interval: check.interval as Interval | null };
  const passed = good.current;
  const wanted = passed?.interval ?? null;
  const [interval, chooseInterval] = useState<Interval | null>(null);
  useEffect(() => chooseInterval(null), [wanted]); // 코드의 주기를 고치면 차트도 그 주기로 돌아간다
  const shownInterval = interval ?? (wanted && MINUTE_INTERVALS.includes(wanted) ? wanted : "1m");
  const preview = usePreview(shown.chart ? passed?.source ?? null : null, code, shownInterval);
  const chatShown = shown.chat;

  return (
    <div ref={grid} className={classes("strategy-grid", width)} style={width === "narrow" ? undefined : { gridTemplateColumns: chatShown ? `minmax(0, 1fr) 8px ${sizes.chat}px` : "minmax(0, 1fr)" }}>
      <div className="strategy-main" style={width === "narrow" ? undefined : { gridTemplateRows: shown.chart ? `minmax(180px, ${sizes.chart}fr) 8px minmax(200px, ${100 - sizes.chart}fr)` : "minmax(0, 1fr)" }}>
        {shown.chart && (
          <>
            <PreviewCard strategy={strategy} source={passed?.source ?? null} stale={check !== null && !check.ok} code={code} interval={shownInterval} onInterval={chooseInterval} codeInterval={wanted} state={preview} />
            <ResizeHandle direction="column" label="차트와 규칙의 높이" onDrag={(delta) => resize((now) => ({ chart: clamp(now.chart + (delta / (grid.current?.clientHeight ?? 600)) * 100, 25, 75) }))} />
          </>
        )}
        <RulesCard strategy={strategy} editor={editor} check={check} checkProblem={checkProblem} kind={passed?.kind ?? null} source={source} preview={preview} cardsShare={sizes.cards} onCardsShare={(delta, total) => resize((now) => ({ cards: clamp(now.cards + (delta / total) * 100, 25, 75) }))} narrow={width === "narrow"} onRun={onRun} save={save} />
      </div>
      {chatShown && (
        <>
          <ResizeHandle direction="row" label="대화 칸의 너비" onDrag={(delta) => resize((now) => ({ chat: clamp(now.chat - delta, 240, 560) }))} />
          <ChatPanel id={strategy.id} kind={passed?.kind ?? null} code={code} source={() => editor.state.get().source} onApply={(next) => editor.change(next)} onClose={() => panes.set((now) => ({ ...now, chat: false }))} />
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 미리 보기

const NO_INDICATORS: [] = [];

function PreviewCard({ strategy, source, stale, code, interval, onInterval, codeInterval, state }: {
  strategy: Strategy; source: string | null; stale: boolean; code: string | null; interval: Interval; onInterval: (interval: Interval) => void; codeInterval: Interval | null; state: PreviewState;
}) {
  useTheme();
  const stock = useStock(code);
  const { preview, problem, busy } = state;
  const events = preview?.events ?? [];
  const [place, setPlace] = useState<number | null>(null);
  const [engine, setEngine] = useState<ChartEngine | null>(null);
  const [runProblem, setRunProblem] = useState<string | null>(null);
  useEffect(() => setPlace(null), [code, interval, source]);
  const at = place === null ? events.length - 1 : Math.min(place, events.length - 1);
  const now = events[at];
  const move = (step: 1 | -1) => {
    const next = clamp(at + step, 0, events.length - 1);
    setPlace(next);
    engine?.reveal(events[next].t, true);
    engine?.pointTo(events[next].t);
  };
  const buys = events.filter((event) => event.kind === "buy").length;
  const sells = events.filter((event) => event.kind === "sell").length;
  const marks = events.length - buys - sells;
  const counted = [buys + sells > 0 && `매수 ${buys}번, 매도 ${sells}번`, marks > 0 && `표시 ${marks}번`].filter(Boolean).join(", ");
  const dots = useMemo<TradeDot[]>(() => filledOf(preview?.orders ?? []).map((fill, index) => ({
    id: `preview:${index}`, t: fill.filled_t, side: fill.side, price: fill.price, title: `${fill.side === "buy" ? "매수" : "매도"} ${number(fill.shares)}주, ${number(fill.price)}원`,
  })), [preview]);
  const layer = useMemo(() => (source ? { name: strategy.name, source, preview: true } : null), [source, strategy.name]);
  const labels = useMemo(() => {
    const counts = new Map<string, { color: string; count: number }>();
    for (const marker of preview?.markers ?? []) {
      const entry = counts.get(marker.label) ?? { color: marker.color, count: 0 };
      entry.count += 1;
      counts.set(marker.label, entry);
    }
    return [...counts];
  }, [preview]);
  const choose = async () => {
    const picked = await pickStock({ title: "차트에 띄울 종목", action: "띄우기" });
    if (picked) previewStock.set(picked.code);
  };
  const trouble = problem ?? runProblem;
  return (
    <section className="card preview-card" aria-label="미리 보기">
      <div className="preview-head">
        <select className="select" aria-label="봉 길이" value={interval} onChange={(event) => onInterval(event.target.value as Interval)}>
          {MINUTE_INTERVALS.map((item) => <option key={item} value={item}>{barLabel(item)}</option>)}
        </select>
        <span className="soft ellipsis" aria-live="polite">
          {trouble ? <span className="row"><Icon name="warn" size={17} /> {trouble}</span>
            : stale ? (source ? "코드에 틀린 곳이 있어서, 마지막으로 통과한 코드로 그렸어요" : "코드의 틀린 곳을 고치면 여기에 그려요")
              : preview ? `${shortDay(preview.day)} 하루 동안 ${counted || "표시한 곳이 없어요"}` : busy ? "마지막 하루를 돌려 보는 중이에요" : ""}
        </span>
        <span className="grow" />
        {now && (
          <span className="event-moves">
            <strong className="ellipsis">{momentLabel(now.t)} <span className={now.kind === "buy" ? "up" : now.kind === "sell" ? "down" : undefined}>{now.label}</span></strong>
            <span className="muted">{at + 1}/{events.length}</span>
            <button type="button" className="icon-button" aria-label="앞의 표시" disabled={at <= 0} onClick={() => move(-1)}><Icon name="left" size={18} /></button>
            <button type="button" className="icon-button" aria-label="다음 표시" disabled={at >= events.length - 1} onClick={() => move(1)}><Icon name="right" size={18} /></button>
          </span>
        )}
      </div>
      <div className="preview-stock">
        <strong>차트에 띄운 종목</strong>
        <button type="button" className="text-button" onClick={() => void choose()}>종목 바꾸기</button>
        {codeInterval && codeInterval !== interval && <span className="muted">코드의 주기는 {barLabel(codeInterval)}이에요. 지금은 {barLabel(interval)}으로 계산해서 결과가 달라요.</span>}
      </div>
      {code && stock !== null ? (
        <MarketChart code={code} interval={interval} indicators={NO_INDICATORS} overlays={NO_INDICATORS} strategy={layer} dots={dots} engineRef={setEngine} onRun={(_, reason) => setRunProblem(reason)} />
      ) : <Empty title="차트에 띄울 종목을 골라 주세요" action={<button type="button" className="button small" onClick={() => void choose()}>종목 고르기</button>} />}
      {preview && (preview.lines.length > 0 || labels.length > 0) && (
        <ul className="preview-legend">
          {preview.lines.map((line, index) => <li key={`${line.name}:${index}`}><i className="line" style={{ background: resolveColor(line.color) }} /> {line.name}</li>)}
          {labels.map(([label, { color, count }]) => <li key={label}><i style={{ background: resolveColor(color, "yellow") }} /> {label} <span className="muted">{count}번</span></li>)}
        </ul>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ 규칙

function RulesCard({ strategy, editor, check, checkProblem, kind, source, preview, cardsShare, onCardsShare, narrow, onRun, save }: {
  strategy: Strategy; editor: CodeEditor; check: CheckResult | null; checkProblem: string | null; kind: Kind; source: string; preview: PreviewState; cardsShare: number; onCardsShare: (delta: number, total: number) => void; narrow: boolean;
  onRun: (strategy: Strategy) => void; save: () => Promise<Strategy | null>;
}) {
  const view = useStore(rulesView);
  const body = useRef<HTMLDivElement>(null);
  const copy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(editor.state.get().source);
      showToast("코드를 복사했어요.", "good");
    } catch {
      showToast("복사하지 못했어요. 코드를 골라서 직접 복사해 주세요.", "warn");
    }
  }, [editor]);
  const cards = check?.ok ? check.cards : null;
  return (
    <section className="card rules-card" aria-label="규칙">
      <div className="rules-head">
        <Segmented label="규칙을 보는 방법" value={view} onChange={(next) => rulesView.set(next)} options={[{ value: "cards", label: "조건 카드" }, { value: "code", label: "코드" }, { value: "both", label: "둘 다" }]} />
        <span className="grow" />
        <button type="button" className="icon-button" aria-label="코드 복사" title="코드 복사" onClick={() => void copy()}><Icon name="copy" size={18} /></button>
      </div>
      <div ref={body} className={classes("rules-body", view)} style={view === "both" && !narrow ? { gridTemplateColumns: `minmax(0, ${cardsShare}fr) 8px minmax(0, ${100 - cardsShare}fr)` } : undefined}>
        {view !== "code" && (
          <div className="rules-cards">
            {cards && cards.length > 0 ? (
              <ConditionCards
                cards={cards} source={source} values={preview.preview?.conditions}
                onEdit={(value, text) => {
                  const now = editor.state.get().source;
                  const from = offsetOf(now, value.line, value.column);
                  // 검사한 뒤에 코드가 바뀌었으면 자리가 어긋난다.
                  if (now.slice(from, from + value.text.length) === value.text) editor.edit(from, from + value.text.length, text);
                }}
              />
            ) : check?.ok && check.kind === "chart" ? (
              <Empty title="사고파는 조건이 없는 차트 전략이에요">차트에 그리기만 해요. 사고팔게 하려면 코드에 buy나 sell을 적거나, 옆의 대화에서 말로 부탁해 보세요.</Empty>
            ) : check && !check.ok ? <Empty title="코드에 틀린 곳이 있어요">고치면 조건 카드가 다시 보여요.</Empty>
              : check ? <Empty title="아직 조건이 없어요">말로 부탁하거나, 코드를 직접 써 보세요.</Empty> : null}
          </div>
        )}
        {view === "both" && !narrow && <ResizeHandle direction="row" label="조건 카드와 코드의 너비" onDrag={(delta) => onCardsShare(delta, body.current?.clientWidth ?? 700)} />}
        {view !== "cards" && <CodePane editor={editor} />}
      </div>
      <CheckLine check={check} problem={checkProblem} onGo={(line, column) => { if (view === "cards") rulesView.set("both"); requestAnimationFrame(() => editor.goTo(line, column)); }} />
      <RunLine strategy={strategy} check={check} checkProblem={checkProblem} kind={kind} onRun={onRun} save={save} />
    </section>
  );
}

const FIELD_NEEDS = [["leader", "기준 종목"], ["relations", "납품 관계"], ["fills", "매매 기록"]] as const;

function CheckLine({ check, problem, onGo }: { check: CheckResult | null; problem: string | null; onGo: (line: number, column: number) => void }) {
  const [open, setOpen] = useState(false);
  if (problem) return <div className="check-line bad" role="status"><strong><Icon name="warn" size={17} /> {problem}</strong></div>;
  if (!check) return <div className="check-line muted"><span className="spinner" /> 검사하는 중이에요</div>;
  if (!check.ok) {
    return (
      <div className="check-line bad" role="status">
        <strong><Icon name="warn" size={17} /> 틀린 곳이 {check.errors.length}개 있어요</strong>
        <ul>
          {check.errors.slice(0, 20).map((error, index) => (
            <li key={index}><button type="button" onClick={() => onGo(error.line, error.column)}><b>{error.line}번째 줄</b> {error.message}</button></li>
          ))}
        </ul>
      </div>
    );
  }
  const needs = FIELD_NEEDS.filter(([key]) => check.requirements[key]).map(([, label]) => label);
  return (
    <div className="check-line" role="status">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}><Icon name="check" size={18} /> 검사를 통과했어요 <Icon name={open ? "up" : "down"} size={14} /></button>
      {open && (
        <dl className="kv small">
          <dt>종류</dt><dd>{check.kind === "chart" ? "차트 전략. 차트에 그려요" : "매매 전략. 사고팔아요"}</dd>
          <dt>계산하는 때</dt><dd>{check.interval ? `${barLabel(check.interval as Interval)}이 끝날 때마다` : "–"}</dd>
          {check.leader && <><dt>기준 종목</dt><dd>{nameOf(check.leader.code)}</dd></>}
          <dt>앞쪽에 더 읽는 봉</dt><dd>{number(check.warmup_bars)}개{check.warmup_capped && " (더 필요하지만 여기까지만 읽어요)"}</dd>
          {needs.length > 0 && <><dt>함께 읽는 것</dt><dd>{needs.join(", ")}</dd></>}
        </dl>
      )}
    </div>
  );
}

function RunLine({ strategy, check, checkProblem, kind, onRun, save }: { strategy: Strategy; check: CheckResult | null; checkProblem: string | null; kind: Kind; onRun: (strategy: Strategy) => void; save: () => Promise<Strategy | null> }) {
  const navigate = useNavigate();
  const { on } = useLive();
  const charts = useChartStrategies();
  const connection = useConnection().data;
  const trade = check?.ok === true && check.kind === "trade";
  const drawing = charts.some((item) => item.id === strategy.id);
  const trading = on?.request.strategy_id === strategy.id;
  // 어느 계좌인지 아직 모르면 모의라고 하지 않는다(FE-ACCT-04).
  const say = checkProblem ? "코드를 검사해야 돌려 볼 수 있어요." : !check ? "" : !check.ok ? "틀린 곳을 고치면 돌려 볼 수 있어요."
    : check.kind === "chart" ? "매매 규칙이 없어서 백테스트는 못 해요."
      : trading ? "지금 켜져 있어요. 코드를 고쳐도 켤 때의 코드로 돌아요."
        : `${!connection ? "" : connection.kind === "real" ? "연결한 실제 계좌로 " : "모의 계좌로 "}사고팔아요. 정한 가격에 체결되지 않을 수 있어요.`;
  const withSaved = async (next: (saved: Strategy) => void) => {
    const saved = await save();
    if (saved) next(saved);
    else showToast("전략을 저장하지 못해서 아직 할 수 없어요. 윗줄의 저장 상태를 봐 주세요.", "warn");
  };
  return (
    <div className="run-line">
      <span className="muted">{say}</span>
      <button type="button" className="button" disabled={!trade} onClick={() => void withSaved((saved) => void navigate(`/backtests?strategy=${saved.id}`))}>백테스트</button>
      {drawing ? <button type="button" className="button danger" onClick={() => turnOffChart(strategy.id)}>차트에서 끄기</button>
        : trading && on ? <button type="button" className="button danger" onClick={() => void turnOffTrade(on)}>끄기</button>
          : <button type="button" className="button primary" disabled={!check?.ok} onClick={() => void withSaved((saved) => (trade ? onRun(saved) : void turnOnChart(saved)))}>{kind === "trade" ? "매매 전략 켜기" : kind === "chart" ? "차트에 켜기" : "켜기"}</button>}
    </div>
  );
}
