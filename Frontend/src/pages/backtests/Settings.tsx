import { useMemo, useRef, useState } from "react";
import { Link } from "@/components/link";
import { Calendar, useMarketDays } from "@/components/Calendar";
import { Icon } from "@/components/Icon";
import { classes, NumberField, Popover } from "@/components/ui";
import { shortDayName } from "@/lib/clock";
import { number, shortWon } from "@/lib/format";
import { nameOf, useStocks } from "@/lib/stocks";
import type { Backtest, CheckResult, Strategy } from "@/lib/types";
import { pickStocks } from "@/shell/StockSearch";
import { useCheckState } from "@/strategy/useCheck";
import { CODE_LIMIT, daysBetween, formProblem, lastPeriod, PERIODS, type BacktestForm } from "./form";

/** 전략을 고르는 칸. 누르면 목록이 칸 아래로 펼쳐진다. */
function StrategyPicker({ strategies, chosen, lost, onChoose }: {
  strategies: Strategy[]; chosen: Strategy | null; lost: Backtest | null; onChoose: (strategyId: number) => void;
}) {
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const shown = lost ? `${lost.name} (지운 전략의 그때 코드)` : chosen?.name ?? (strategies.length ? "골라 주세요" : "아직 전략이 없어요");
  return (
    <>
      <button ref={setAnchor} id="backtest-strategy" type="button" className={classes("select ellipsis", open && "open", !chosen && !lost && "muted")} aria-haspopup="listbox" aria-expanded={open} disabled={strategies.length === 0} onClick={() => setOpen((now) => !now)}>
        {shown}
      </button>
      {open && (
        <Popover anchor={anchor} onClose={() => setOpen(false)} width={anchor?.offsetWidth} gap={-1} className="menu strategy-options" label="전략 고르기">
          <div role="listbox" aria-label="전략">
            {strategies.map((item) => {
              const on = item.id === chosen?.id;
              return (
                <button key={item.id} type="button" role="option" aria-selected={on} data-autofocus={on ? "" : undefined} className={classes("menu-item", on && "active")} onClick={() => { onChoose(item.id); setOpen(false); anchor?.focus(); }}>
                  <span className="grow ellipsis">{item.name}</span>{on && <Icon name="check" size={16} />}
                </button>
              );
            })}
          </div>
        </Popover>
      )}
    </>
  );
}

/** 설정 칸. 전략, 종목, 기간, 돈을 정해 돌린다(FE-BT-01, FE-BT-02). */
export function SettingsCard({ form, onChange, strategies, opened, blocked, busy, onRun }: {
  form: BacktestForm; onChange: (patch: Partial<BacktestForm>) => void; strategies: Strategy[];
  /** 지금 연 결과. 지운 전략이면 그때의 코드로 다시 돌릴 수 있다. */
  opened: Backtest | null;
  /** 도는 것이 있거나 50개를 채워 새로 돌리지 못하는 까닭. */
  blocked: string | null; busy: boolean;
  onRun: (source: string, strategyId: number | null) => void;
}) {
  const market = useMarketDays();
  const days = useMemo(() => (market.data?.days ?? []).filter((day) => day.ready).map((day) => day.day), [market.data]);
  const strategy = strategies.find((item) => item.id === form.strategyId) ?? null;
  const lost = !strategy && opened !== null && form.strategyId === opened.request.strategy_id ? opened : null;
  const source = strategy?.source ?? lost?.request.source ?? null;
  const checked = useCheckState(source);
  const { check } = checked;
  useStocks(useMemo(() => [...form.codes, ...(check?.leader ? [check.leader.code] : [])], [form.codes, check]));
  const problem = blocked ?? formProblem(form, checked, days, source);
  const chosen = daysBetween(days, form.from, form.to);
  const add = async () => {
    const codes = await pickStocks({ title: "거래 대상 종목 고르기", action: "넣기", chosen: form.codes, limit: CODE_LIMIT });
    onChange({ codes });
  };
  return (
    <section className="card card-pad backtest-settings" aria-label="설정">
      <h2>설정</h2>
      <div className="field">
        <span className="row"><label htmlFor="backtest-strategy" className="grow">전략</label>{strategy && <Link className="link" to={`/strategies/${strategy.id}`}>전략 열기</Link>}</span>
        <StrategyPicker strategies={strategies} chosen={strategy} lost={lost} onChoose={(strategyId) => onChange({ strategyId })} />
        <CodeState check={check} />
      </div>
      <div className="field">
        <span className="row"><span className="label grow">거래 대상 종목</span>{form.codes.length > 0 && <span className="muted small-text">{form.codes.length}/{CODE_LIMIT}</span>}</span>
        <div className="code-chips">
          {form.codes.map((code) => (
            <span key={code} className="chip small">{nameOf(code)}<button type="button" aria-label={`${nameOf(code)} 빼기`} onClick={() => onChange({ codes: form.codes.filter((item) => item !== code) })}><Icon name="close" size={14} /></button></span>
          ))}
          <button type="button" className="button small" onClick={() => void add()}><Icon name="plus" size={16} /> 종목 더하기</button>
        </div>
        <p className="hint">코드에는 종목이 적혀 있지 않아서 여기서 골라요. {CODE_LIMIT}개까지 한 계좌의 돈으로 사고팔아요.</p>
      </div>
      {check?.leader && (
        <div className="field">
          <span className="label">기준 종목</span>
          <Link className="button wide" to={strategy ? `/strategies/${strategy.id}` : `/stock/${check.leader.code}`}>{nameOf(check.leader.code)}</Link>
          <p className="hint">코드의 leader가 가리키는 회사예요. 이 종목의 값으로 조건을 봐요. 바꾸려면 코드를 고쳐요.</p>
        </div>
      )}
      <PeriodField form={form} onChange={onChange} days={days} chosen={chosen.length} />
      <div className="field">
        <span className="label">시작 금액</span>
        <NumberField label="시작 금액" value={form.cash} onChange={(cash) => onChange({ cash })} unit="원" max={100_000_000_000} buttons={false} />
        {form.cash !== null && form.cash >= 10_000 && <p className="hint">{shortWon(form.cash)}</p>}
      </div>
      <div className="cost-fields">
        <div className="field">
          <span className="label">수수료</span>
          <NumberField label="수수료" value={form.fee} onChange={(fee) => onChange({ fee })} unit="%" digits={3} max={1} buttons={false} />
          <p className="hint">사고팔 때 각각</p>
        </div>
        <div className="field">
          <span className="label">세금</span>
          <NumberField label="세금" value={form.tax} onChange={(tax) => onChange({ tax })} unit="%" digits={3} max={1} buttons={false} />
          <p className="hint">팔 때만</p>
        </div>
      </div>
      <button type="button" className="button primary large wide" disabled={problem !== null || busy} onClick={() => source !== null && onRun(source, strategy?.id ?? null)}>백테스트 실행</button>
      {problem && <p className={classes("hint", blocked !== null && "up")} role="status">{problem}</p>}
    </section>
  );
}

function CodeState({ check }: { check: CheckResult | null }) {
  if (!check || (check.ok && check.kind === "trade")) return null;
  return <p className="hint up">{check.ok ? "매매 규칙이 없는 차트 전략이에요." : `코드에 틀린 곳이 ${number(check.errors.length)}개 있어요.`}</p>;
}

function PeriodField({ form, onChange, days, chosen }: { form: BacktestForm; onChange: (patch: Partial<BacktestForm>) => void; days: string[]; chosen: number }) {
  // 두 달력은 같은 자리에서 열린다(FE-BT-02).
  const anchor = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<"from" | "to" | null>(null);
  const known = useMemo(() => new Set(days), [days]);
  const last = days.at(-1);
  // 첫날과 마지막 날은 따로 고른다. 첫날이 마지막 날보다 늦어지면 마지막 날을 첫날에 맞춘다.
  const pick = (day: string) => {
    if (open === "from") onChange({ from: day, to: form.to && form.to >= day ? form.to : day });
    else onChange({ to: day });
    setOpen(null);
  };
  const enabled = (day: string) => known.has(day) && (open === "from" || !form.from || day >= form.from);
  return (
    <div className="field">
      <span className="row"><span className="label grow">기간</span>{chosen > 0 && <span className="muted small-text">거래일 {chosen}일</span>}</span>
      <div className="code-chips">
        {PERIODS.map((count) => {
          const period = lastPeriod(days, count);
          const on = period !== null && form.from === period.from && form.to === period.to;
          return <button key={count} type="button" className="chip" aria-pressed={on} disabled={period === null} onClick={() => period && onChange(period)}>{count} 거래일</button>;
        })}
      </div>
      <div ref={anchor} className="period-days">
        <button type="button" className="button small" aria-label="첫날 고르기" aria-expanded={open === "from"} onClick={() => setOpen(open === "from" ? null : "from")}>{form.from ? shortDayName(form.from) : "첫날"}</button>
        <span className="muted">~</span>
        <button type="button" className="button small" aria-label="마지막 날 고르기" aria-expanded={open === "to"} onClick={() => setOpen(open === "to" ? null : "to")}>{form.to ? shortDayName(form.to) : "마지막 날"}</button>
      </div>
      {open && anchor.current && (
        <Popover anchor={anchor.current} onClose={() => setOpen(null)} below label={open === "from" ? "첫날" : "마지막 날"}>
          <p className="calendar-note">{open === "from" ? "첫날" : "마지막 날"}을 골라 주세요</p>
          <Calendar key={open} value={open === "from" ? form.from : form.to} enabled={enabled} first={days[0]} last={last} range={form.from && form.to ? [form.from, form.to] : null} onChange={pick} />
        </Popover>
      )}
    </div>
  );
}
