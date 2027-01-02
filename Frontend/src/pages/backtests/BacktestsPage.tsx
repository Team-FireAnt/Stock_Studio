import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useMarketDays } from "@/components/Calendar";
import { Icon } from "@/components/Icon";
import { classes, confirmAction, Empty, Loaded, Problem, Skeleton } from "@/components/ui";
import { api, ApiError, reasonOf } from "@/lib/api";
import { momentLabel, shortDay } from "@/lib/clock";
import { number, percent, toneOf } from "@/lib/format";
import { forget, invalidate, setQueryData } from "@/lib/query";
import { runSettings } from "@/lib/settings";
import { useStocks } from "@/lib/stocks";
import { showToast } from "@/lib/toast";
import type { Backtest, BacktestListItem, BacktestResult } from "@/lib/types";
import { KEYS } from "@/lib/user-socket";
import { useStrategies } from "@/strategy/live";
import { CodeDialog } from "./CodeDialog";
import { CompareCard } from "./CompareCard";
import { EQUITY_INTERVAL, worstTrade } from "./curve";
import { EquityCard } from "./EquityCard";
import { firstChoice, formOf, lastPeriod, savedForm, type BacktestForm } from "./form";
import { SettingsCard } from "./Settings";
import { NoTradeCard, StockCards } from "./StockCard";
import { requestLine, SummaryCard } from "./SummaryCard";
import { useBacktest, useBacktests } from "./useBacktest";
import "@/strategy/strategy.css";
import "./backtests.css";

export default function BacktestsPage() {
  const params = useParams();
  const id = params.id && /^\d+$/.test(params.id) ? Number(params.id) : null;
  const { strategies } = useStrategies();
  const list = useBacktests();
  const opened = useBacktest(id);
  const { form, change } = useForm(opened.backtest ?? null);
  const { busy, start, remove } = useRunner(form);
  const limit = list.query.data?.limit ?? 50;
  const blocked = list.running ? `돌고 있는 백테스트가 있어요. 한 번에 하나만 돌릴 수 있어요.`
    : list.query.data && list.query.data.count >= limit ? `결과를 ${limit}개까지 둘 수 있는데 모두 찼어요. 지난 백테스트에서 지울 것을 골라 주세요.` : null;
  const main = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // 아래로 내려 본 채 다른 결과를 열거나 새로 돌리면, 새 결과의 맨 위부터 보인다.
    const box = main.current;
    if (id === null || !box) return;
    const top = box.getBoundingClientRect().top - (document.getElementById("main")?.getBoundingClientRect().top ?? 0);
    if (top < 0 || top > window.innerHeight * 0.6) box.scrollIntoView();
  }, [id]);
  return (
    <div className="page backtest-page">
      <header className="page-head"><h1>백테스트</h1><p className="soft">지난 시세로 전략을 처음부터 다시 돌려요.</p></header>
      <div className="backtest-grid">
        <div className="backtest-side">
          <SettingsCard form={form} onChange={change} strategies={strategies} opened={opened.backtest ?? null} blocked={blocked} busy={busy} onRun={(source, strategyId) => void start(source, strategyId)} />
          <PastList list={list} opened={id} onDelete={remove} />
        </div>
        <div ref={main} className="backtest-main">
          {id === null ? (
            <section className="card"><Empty icon="chart" title="아직 연 결과가 없어요">전략과 기간을 고르고 백테스트를 실행하거나, 지난 백테스트를 골라 다시 볼 수 있어요.</Empty></section>
          ) : opened.backtest ? <Opened key={id} backtest={opened.backtest} list={list.query.data?.backtests ?? []} onDelete={remove} />
            : opened.error ? <section className="card"><Problem error={opened.error} onRetry={() => void opened.reload()} title="결과를 열지 못했어요" /></section>
              : <section className="card card-pad"><Skeleton rows={8} height={28} /></section>}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 설정과 실행

/** 설정 칸의 값. 결과를 열면 그때의 설정으로 바뀐다(FE-BT-04). 전략 화면에서 오면 그 전략이 골라져 있다. */
function useForm(opened: Backtest | null) {
  const [search] = useSearchParams();
  const wanted = Number(search.get("strategy")) || null;
  const days = useMarketDays().data?.days;
  const { strategies, query } = useStrategies();
  const [form, setForm] = useState<BacktestForm>(() => {
    const saved = savedForm.get();
    const codes = saved.codes.length ? saved.codes : runSettings.get().codes;
    return { ...saved, codes, strategyId: wanted ?? saved.strategyId };
  });
  const change = useCallback((patch: Partial<BacktestForm>) => setForm((now) => {
    const next = { ...now, ...patch };
    savedForm.set(next);
    return next;
  }), []);
  const shown = useRef<number | null>(null);
  useEffect(() => {
    if (!opened || shown.current === opened.id) return;
    shown.current = opened.id;
    setForm(formOf(opened.request));
  }, [opened]);
  useEffect(() => {
    if (!days || (form.from && form.to)) return;
    const period = lastPeriod(days.filter((day) => day.ready).map((day) => day.day), 5);
    if (period) setForm((now) => (now.from && now.to ? now : { ...now, ...period }));
  }, [days, form.from, form.to]);
  const loaded = query.data !== undefined;
  useEffect(() => {
    // 저장해 둔 전략이 지워졌거나 다른 서버의 것이면 안 고른 것으로 되돌린다. 아래에서 첫 전략을 다시 고른다.
    const gone = form.strategyId;
    if (!loaded || gone === null || gone === opened?.request.strategy_id || strategies.some((item) => item.id === gone)) return;
    setForm((now) => (now.strategyId === gone ? { ...now, strategyId: null } : now));
  }, [loaded, strategies, form.strategyId, opened]);
  const lost = opened !== null && opened.request.strategy_id === null; // 지운 전략의 결과. 설정 칸에는 그때의 코드가 골라진다(FE-BT-04)
  useEffect(() => {
    if (form.strategyId !== null || lost || strategies.length === 0) return;
    let alive = true;
    void firstChoice(strategies).then((strategyId) => alive && setForm((now) => (now.strategyId === null ? { ...now, strategyId } : now)));
    return () => {
      alive = false;
    };
  }, [strategies, form.strategyId, lost]);
  return { form, change };
}

function useRunner(form: BacktestForm) {
  const navigate = useNavigate();
  const { id } = useParams();
  const [busy, setBusy] = useState(false);
  const start = async (source: string, strategyId: number | null) => {
    setBusy(true);
    savedForm.set(form);
    try {
      const made = await api.post<Backtest>(KEYS.backtests, {
        strategy_id: strategyId, source, codes: form.codes, from: form.from, to: form.to, cash: form.cash, fee_pct: form.fee, tax_pct: form.tax, equity_interval: EQUITY_INTERVAL,
      });
      setQueryData<Backtest>(`${KEYS.backtests}/${made.id}`, made);
      invalidate((key) => key === KEYS.backtests);
      void navigate(`/backtests/${made.id}`);
    } catch (error) {
      showToast(reasonOf(error), error instanceof ApiError && (error.code === "running" || error.code === "full") ? "warn" : "bad");
      invalidate((key) => key === KEYS.backtests);
    } finally {
      setBusy(false);
    }
  };
  const remove = useCallback(async (target: Pick<Backtest, "id" | "name" | "status" | "created">) => {
    const running = target.status === "running";
    const yes = await confirmAction({
      title: running ? "백테스트를 멈출까요?" : "이 결과를 지울까요?", yes: running ? "멈추기" : "지우기", danger: true,
      body: running ? "지금까지 계산한 것은 남지 않아요." : `${momentLabel(target.created)}에 돌린 ${target.name}의 결과예요. 되돌릴 수 없어요.`,
    });
    if (!yes) return;
    try {
      await api.delete(`${KEYS.backtests}/${target.id}`);
      if (id === String(target.id)) void navigate("/backtests", { replace: true });
      forget((key) => key === `${KEYS.backtests}/${target.id}`);
      invalidate((key) => key === KEYS.backtests);
      showToast(running ? "백테스트를 멈췄어요." : "결과를 지웠어요.");
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  }, [id, navigate]);
  return { busy, start, remove };
}

// ------------------------------------------------------------------ 지난 백테스트

function PastList({ list, opened, onDelete }: { list: ReturnType<typeof useBacktests>; opened: number | null; onDelete: (target: BacktestListItem) => Promise<void> }) {
  const navigate = useNavigate();
  const [shown, setShown] = useState(10);
  return (
    <section className="card past-list" aria-label="지난 백테스트">
      <div className="card-head"><h2>지난 백테스트</h2>{list.query.data && list.query.data.count > 0 && <span className="muted small-text">{list.query.data.count}/{list.query.data.limit}</span>}</div>
      <Loaded query={list.query} rows={3}>
        {(data) => (data.backtests.length === 0 ? <p className="muted past-empty">아직 돌린 것이 없어요.</p> : (
          <>
            <ul>
              {data.backtests.slice(0, shown).map((item) => (
                <li key={item.id} className={classes(item.id === opened && "active")}>
                  <button type="button" className="past-row" aria-current={item.id === opened || undefined} onClick={() => void navigate(`/backtests/${item.id}`)}>
                    <span className="row"><strong className="grow ellipsis">{item.name}</strong><PastState item={item} progress={list.progress?.id === item.id ? list.progress.progress : null} /></span>
                    <small className="muted">{shortDay(item.request.from)}~{shortDay(item.request.to)}{item.result && ` · ${number(item.result.summary.trade_count)}번`}<span className="past-time">{momentLabel(item.created)}</span></small>
                  </button>
                  <button type="button" className="icon-button" aria-label={`${item.name} ${item.status === "running" ? "멈추기" : "지우기"}`} onClick={() => void onDelete(item)}><Icon name={item.status === "running" ? "close" : "trash"} size={16} /></button>
                </li>
              ))}
            </ul>
            {data.backtests.length > shown && <button type="button" className="button small more" onClick={() => setShown(data.backtests.length)}>모두 보기</button>}
          </>
        ))}
      </Loaded>
    </section>
  );
}

function PastState({ item, progress }: { item: BacktestListItem; progress: number | null }) {
  if (item.status === "running") return <span className="row muted"><span className="spinner" />{Math.floor(Math.max(progress ?? 0, item.progress) * 100)}%</span>;
  if (item.status === "failed") return <span className="up">실패</span>;
  const value = item.result?.summary.return_pct ?? null;
  return <b className={toneOf(value)}>{percent(value)}</b>;
}

// ------------------------------------------------------------------ 연 결과

function Opened({ backtest, list, onDelete }: { backtest: Backtest; list: BacktestListItem[]; onDelete: (target: Backtest) => Promise<void> }) {
  const { strategies } = useStrategies();
  const [code, setCode] = useState(false);
  useStocks(useMemo(() => [...backtest.request.codes, ...(backtest.result?.leader ? [backtest.result.leader] : [])], [backtest]));
  const strategy = strategies.find((item) => item.id === backtest.request.strategy_id) ?? null;
  const { result } = backtest;
  const others = useMemo(() => list.filter((item) => item.id !== backtest.id && item.status === "done" && item.request.strategy_id !== null && item.request.strategy_id === backtest.request.strategy_id), [list, backtest]);
  if (backtest.status === "running") return <RunningCard backtest={backtest} onStop={() => void onDelete(backtest)} />;
  if (backtest.status === "failed" || !result) {
    return (
      <section className="card">
        <Empty icon="warn" title="백테스트를 끝내지 못했어요" action={<button type="button" className="button small" onClick={() => void onDelete(backtest)}>이 기록 지우기</button>}>{backtest.error ?? "까닭을 알 수 없어요."}</Empty>
      </section>
    );
  }
  return (
    <>
      <SummaryCard backtest={backtest} result={result} onCode={() => setCode(true)} onDelete={() => void onDelete(backtest)} />
      <ResultCards backtest={backtest} result={result} />
      <CompareCard backtest={backtest} result={result} others={others} />
      {code && <CodeDialog backtest={backtest} strategy={strategy} onClose={() => setCode(false)} />}
    </>
  );
}

function ResultCards({ backtest, result }: { backtest: Backtest; result: BacktestResult }) {
  // 디버거에서 돌아와도 고른 거래가 그대로 있게 주소에 둔다.
  const [search, setSearch] = useSearchParams();
  const wanted = Number(search.get("trade"));
  const picked = result.trades.find((trade) => trade.no === wanted) ?? worstTrade(result.trades);
  const pick = useCallback((no: number) => setSearch({ trade: String(no) }, { replace: true, preventScrollReset: true }), [setSearch]);
  return (
    <>
      <EquityCard result={result} cash={backtest.request.cash} interval={backtest.request.equity_interval} picked={picked?.no ?? null} onPick={pick} />
      {picked ? <StockCards id={backtest.id} result={result} from={backtest.request.from} to={backtest.request.to} picked={picked} onPick={pick} /> : <NoTradeCard result={result} />}
    </>
  );
}

function RunningCard({ backtest, onStop }: { backtest: Backtest; onStop: () => void }) {
  const done = Math.floor(backtest.progress * 100);
  const waiting = (backtest.queue_ahead ?? 0) > 0;
  return (
    <section className="card card-pad running-card" aria-label="진행 상황">
      <h2>{backtest.name}</h2>
      <p className="muted">{requestLine(backtest.request, null)}</p>
      <div className="row"><strong className="running-number">{waiting ? "차례를 기다려요" : `${done}%`}</strong><span className="grow" /><button type="button" className="button small" onClick={onStop}>멈추기</button></div>
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={done} aria-label="백테스트 진행"><span style={{ width: `${done}%` }} /></div>
      <p className="muted small-text">{waiting ? `앞에 ${number(backtest.queue_ahead)}개가 돌고 있어요.` : "지난 시세를 봉 하나씩 넘기며 계산하고 있어요."} 다른 화면으로 가도 계속 돌고, 끝나면 알려 드려요.</p>
    </section>
  );
}
