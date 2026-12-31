import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { CodeEditor } from "@/alchemy/CodeEditor";
import { Icon } from "@/components/Icon";
import { classes, Dialog, Empty, PopoverButton, Problem, Skeleton, useSize } from "@/components/ui";
import { DiffView } from "@/alchemy/DiffView";
import { api, ApiError } from "@/lib/api";
import { peekQueryData } from "@/lib/query";
import type { WidthClass } from "@/lib/settings";
import { createStore, useStore } from "@/lib/store";
import type { CheckResult, Strategy } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { pickStock } from "@/shell/StockSearch";
import { useLive, useStrategies } from "@/strategy/live";
import { LivePanel } from "@/strategy/LivePanel";
import { OnOff } from "@/strategy/OnOff";
import { RunDialog } from "@/strategy/RunDialog";
import { useCheckState, type Checked } from "@/strategy/useCheck";
import { SharePage } from "./SharePage";
import { lastStrategy, NAME_LIMIT, NewStrategyList, previewStock, StrategyActions, StrategyListButton, ViewTabs, type StrategyView } from "./shared";
import { StrategyFile, type FileState } from "./StrategyFile";
import { panes, Workspace } from "./Workspace";
import "@/strategy/strategy.css";
import "./strategies.css";

export default function StrategiesPage() {
  const { id, view } = useParams();
  if (id === "share") return <SharePage postId={view ? Number(view) : null} writing={null} />;
  if (id === "new") return <NewPage />;
  const number = Number(id);
  if (id && !(Number.isInteger(number) && number > 0)) return <Empty title="없는 전략이에요">주소를 다시 확인해 주세요.</Empty>;
  if (id && view === "share") return <SharePage key={id} postId={null} writing={number} />;
  if (id) return <OpenStrategy key={id} id={number} view={view === "live" ? "live" : "edit"} />;
  return <OpenLast />;
}

/** 주소에 전략이 없으면 마지막에 열었던 것, 없으면 첫 전략, 그것도 없으면 새로 만드는 자리로 간다. */
function OpenLast() {
  const { strategies, query } = useStrategies();
  const last = useStore(lastStrategy);
  if (!query.data) return query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <div className="page"><Skeleton rows={6} height={44} /></div>;
  const next = strategies.find((strategy) => strategy.id === last) ?? strategies[0];
  return <Navigate replace to={next ? `/strategies/${next.id}` : "/strategies/new"} />;
}

function NewPage() {
  const [search] = useSearchParams();
  const code = search.get("code");
  useEffect(() => {
    if (code) previewStock.set(code.toUpperCase());
  }, [code]);
  return (
    <div className="strategy-page">
      <header className="card strategy-head">
        <StrategyListButton current={null} />
        <h1>새 전략</h1>
        <ViewTabs value="edit" id={null} />
      </header>
      <section className="card card-pad new-page">
        <h2>어디에서 시작할까요?</h2>
        <p className="soft">전략은 Alchemy 코드 하나예요. 빈 전략에서 말로 부탁하며 만들거나, 예제를 열어 고쳐 보세요.</p>
        <NewStrategyList />
      </section>
    </div>
  );
}

interface Session { file: StrategyFile; editor: CodeEditor; strategy: Strategy }

/** 목록에서 읽어 둔 것을 바로 열고 서버의 마지막 것을 뒤에서 읽는다(FE-UI-06). 그사이 다른 곳에서 고쳤으면 다른 탭이 저장한 것과 똑같이 다룬다. */
function useSession(id: number): { session: Session | null; error: unknown; retry: () => void } {
  const [state, setState] = useState<{ session: Session | null; error: unknown }>({ session: null, error: null });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    let close = () => {};
    let opened: StrategyFile | null = null;
    const start = (strategy: Strategy) => {
      const file = new StrategyFile(strategy);
      const editor = new CodeEditor(file.start);
      opened = file;
      file.onReplace = (source) => editor.change(source);
      editor.onPickLeader = () => void pickStock({ title: "기준 종목 고르기", action: "고르기" }).then((stock) => stock && editor.setLeader(stock.code));
      const stop = editor.state.subscribe(() => file.edit(editor.state.get().source));
      close = () => {
        stop();
        file.close();
        editor.destroy();
      };
      setState({ session: { file, editor, strategy }, error: null });
      lastStrategy.set(id);
    };
    const known = peekQueryData<{ strategies: Strategy[] }>(KEYS.strategies)?.strategies.find((item) => item.id === id);
    if (known) start(known);
    api.get<Strategy>(`/api/strategies/${id}`).then((strategy) => {
      if (!alive) return;
      if (opened) opened.receive(strategy);
      else start(strategy);
    }).catch((error: unknown) => {
      // 잠깐 읽지 못한 것이면 열어 둔 것을 그대로 쓴다. 지운 전략이면 닫는다.
      if (alive && (!opened || (error instanceof ApiError && error.status === 404))) setState({ session: null, error });
    });
    return () => {
      alive = false;
      close();
      setState({ session: null, error: null });
    };
  }, [id, attempt]);
  return { ...state, retry: () => setAttempt((now) => now + 1) };
}

function OpenStrategy({ id, view }: { id: number; view: StrategyView }) {
  const { session, error, retry } = useSession(id);
  if (error) return <div className="strategy-page"><header className="card strategy-head"><StrategyListButton current={id} /></header><section className="card"><Problem error={error} onRetry={retry} title="전략을 열지 못했어요" /></section></div>;
  if (!session) return <div className="strategy-page"><Skeleton rows={6} height={44} /></div>;
  return <StrategyScreen session={session} view={view} />;
}

const CHECK_AFTER = 250; // FE-STRAT-06

/** 입력이 멈추면 검사한다. 검사하는 동안에는 앞의 결과를 그대로 둔다. `checked`는 그 결과가 나온 코드다. */
function useTypedCheck(editor: CodeEditor): Checked & { checked: string } {
  const { source } = useStore(editor.state);
  const [asked, setAsked] = useState(source);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(source), CHECK_AFTER);
    return () => clearTimeout(timer);
  }, [source]);
  const { check, problem } = useCheckState(asked);
  const last = useRef<{ source: string; check: CheckResult | null }>({ source, check: null });
  if (check) last.current = { source: asked, check };
  useEffect(() => {
    if (check && asked === source) editor.setErrors(check.errors); // 그사이 더 적었으면 틀린 곳의 자리가 어긋난다
  }, [editor, check, asked, source]);
  return { check: last.current.check, problem, checked: last.current.source };
}

const renamingStore = createStore(false);

function StrategyScreen({ session, view }: { session: Session; view: StrategyView }) {
  const { file, editor } = session;
  const state = useStore(file.state);
  const [box, size] = useSize<HTMLDivElement>();
  const width: WidthClass = size.width >= 1000 ? "wide" : size.width >= 760 ? "middle" : "narrow";
  const { check, problem, checked } = useTypedCheck(editor);
  const [running, setRunning] = useState<Strategy | null>(null);
  const strategy: Strategy = { ...session.strategy, name: state.name, source: checked };
  const save = useCallback(() => file.flush(), [file]);

  useEffect(() => {
    document.title = `${state.name} · Stock Studio`;
    return () => {
      document.title = "Stock Studio";
    };
  }, [state.name]);
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void file.flush();
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [file]);

  return (
    <div ref={box} className={classes("strategy-page", view === "edit" && "filled", width)}>
      <header className="card strategy-head">
        <StrategyListButton current={file.id} />
        <NameField name={state.name} onRename={(name) => file.rename(name)} />
        <OnOff strategy={strategy} onRun={setRunning} before={save} />
        <ViewTabs value={view} id={file.id} />
        <span className="grow" />
        {view === "edit" && <HeadTools file={file} editor={editor} state={state} />}
        <PopoverButton label="전략의 할 일" buttonClass="icon-button" className="menu" align="right" button={<Icon name="more" size={20} />}>
          {(close) => <StrategyActions strategy={strategy} onDone={close} onRename={() => renamingStore.set(true)} />}
        </PopoverButton>
      </header>
      {view === "edit" && size.width > 0 && <Workspace strategy={strategy} editor={editor} check={check} checkProblem={problem} source={checked} width={width} onRun={setRunning} save={save} />}
      {view === "live" && <LiveView strategy={strategy} check={check} onRun={async () => { const saved = await save(); if (saved) setRunning(saved); }} />}
      {running && <RunDialog strategy={running} onClose={() => setRunning(null)} />}
      {state.theirs && <ConflictDialog file={file} mine={editor.state.get().source} theirs={state.theirs} />}
    </div>
  );
}

function NameField({ name, onRename }: { name: string; onRename: (name: string) => void }) {
  const editing = useStore(renamingStore);
  useEffect(() => () => renamingStore.set(false), []);
  if (!editing) {
    return (
      <span className="strategy-name">
        <h1 title={name}>{name}</h1>
        <button type="button" className="icon-button" aria-label="이름 바꾸기" onClick={() => renamingStore.set(true)}><Icon name="pencil" size={17} /></button>
      </span>
    );
  }
  return (
    <input
      className="input strategy-rename" autoFocus defaultValue={name} maxLength={NAME_LIMIT} aria-label="전략 이름" onFocus={(event) => event.target.select()}
      onKeyDown={(event) => {
        if (event.key === "Enter" && !event.nativeEvent.isComposing) event.currentTarget.blur();
        if (event.key === "Escape") {
          event.currentTarget.value = name;
          event.currentTarget.blur();
        }
      }}
      onBlur={(event) => {
        const next = event.target.value.trim();
        renamingStore.set(false);
        if (next && next !== name) onRename(next);
      }}
    />
  );
}

function HeadTools({ file, editor, state }: { file: StrategyFile; editor: CodeEditor; state: FileState }) {
  const { canUndo, canRedo } = useStore(editor.state);
  const shown = useStore(panes);
  return (
    <>
      <span className={classes("save-state", state.save === "failed" && "up")} role="status">
        {state.save === "saved" && <><Icon name="check" size={16} /> <span className="save-text">저장했어요</span></>}
        {(state.save === "waiting" || state.save === "saving") && <><span className="spinner" /> <span className="save-text">저장하는 중</span></>}
        {state.save === "failed" && <><Icon name="warn" size={16} /> <span title={state.problem ?? undefined}>저장하지 못했어요</span> <button type="button" className="text-button" onClick={() => file.retry()}>다시 저장</button></>}
        {state.save === "conflict" && <><Icon name="warn" size={16} /> 저장을 멈췄어요</>}
      </span>
      <button type="button" className="icon-button" aria-label="되돌리기" title="되돌리기" disabled={!canUndo} onClick={editor.undo}><Icon name="undo" size={19} /></button>
      <button type="button" className="icon-button" aria-label="다시 하기" title="다시 하기" disabled={!canRedo} onClick={editor.redo}><Icon name="redo" size={19} /></button>
      <span className="head-line" />
      <button type="button" className={classes("icon-button", shown.chart && "active")} aria-pressed={shown.chart} aria-label="차트 보이기" title="차트" onClick={() => panes.set((now) => ({ ...now, chart: !now.chart }))}><Icon name="candle" size={19} /></button>
      <button type="button" className={classes("icon-button", shown.chat && "active")} aria-pressed={shown.chat} aria-label="AI 대화 보이기" title="AI 대화" onClick={() => panes.set((now) => ({ ...now, chat: !now.chat }))}><Icon name="chat" size={19} /></button>
    </>
  );
}

/** 다른 탭이나 다른 기기에서 같은 전략을 고쳤을 때(FE-STRAT-04). */
function ConflictDialog({ file, mine, theirs }: { file: StrategyFile; mine: string; theirs: Strategy }) {
  return (
    <Dialog
      title="다른 곳에서도 이 전략을 고쳤어요" width={680} onClose={() => {}}
      foot={<>
        <button type="button" className="button" onClick={() => file.resolve("theirs")}>저장된 것 불러오기</button>
        <button type="button" className="button primary" onClick={() => file.resolve("mine")}>이 창의 것 남기기</button>
      </>}
    >
      <p className="soft">둘 가운데 하나만 남아요. 아래는 저장된 것에서 이 창의 것으로 가며 바뀐 줄이에요.</p>
      <DiffView before={theirs.source} after={mine} label="두 코드에서 다른 줄" />
    </Dialog>
  );
}

function LiveView({ strategy, check, onRun }: { strategy: Strategy; check: CheckResult | null; onRun: () => void }) {
  const navigate = useNavigate();
  const { on } = useLive();
  const chart = check?.ok === true && check.kind === "chart";
  if (chart) {
    return (
      <section className="card card-pad">
        <Empty title="차트 전략은 실행 기록이 없어요" action={<button type="button" className="button small" onClick={() => void navigate(`/strategies/${strategy.id}`)}>만들기로 가기</button>}>
          켜 두면 종목 화면과 멀티차트의 차트에 그려요. 주문은 내지 않아요.
        </Empty>
      </section>
    );
  }
  const other = on && on.request.strategy_id !== strategy.id;
  return (
    <>
      {other && <p className="notice">지금 켜져 있는 매매 전략은 {on.name}이에요. 매매 전략은 하나만 켤 수 있어요.</p>}
      <LivePanel empty={<Empty title="켜 둔 매매 전략이 없어요" action={<button type="button" className="button primary small" disabled={!check?.ok} onClick={onRun}>이 전략 켜기</button>}>켜 두면 봉이 끝날 때마다 조건을 보고, 맞으면 주문을 내요. 창을 닫아도 서버에서 돌아요.</Empty>} />
    </>
  );
}
