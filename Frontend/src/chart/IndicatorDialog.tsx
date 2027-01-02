import { lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { Link } from "@/components/link";
import { StockName } from "@/components/stock";
import { classes, Dialog, NumberField, PopoverButton, Skeleton, Toggle } from "@/components/ui";
import { api, withParams } from "@/lib/api";
import { number, percent, short, shortWon, toneOf } from "@/lib/format";
import { marketSocket } from "@/lib/market-socket";
import { useQuery } from "@/lib/query";
import { marketLabel, nameOf, rememberStocks, useLiveStock } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import type { Stock, Strategy } from "@/lib/types";
import { useUser } from "@/lib/user";
import { pickStock } from "@/shell/StockSearch";
import { useStockDetail } from "@/stock/detail";
import { turnOffChart, turnOnChart, useChartStrategies, useStrategies } from "@/strategy/live";
import { checkSource } from "@/vm/client";
import { clampLength, indicatorName, INDICATORS, LENGTH_MAX, LENGTH_MIN, type Indicator, type IndicatorKind } from "@/vm/indicators";
import { COLOR_NAMES, LINE_COLORS, resolveColor, type ColorName } from "./colors";
import { useOverlays } from "./MarketChart";
import type { ChartSettings, OverlaySetting } from "./settings";

const CodeView = lazy(() => import("@/alchemy/CodePane").then((module) => ({ default: module.CodeView })));

type Compare = ChartSettings["compare"];
type IndexCode = NonNullable<Compare>;
const INDICES: { code: IndexCode; label: string }[] = [{ code: "KOSPI", label: "코스피" }, { code: "KOSDAQ", label: "코스닥" }];
const SINGLE: IndicatorKind[] = ["volume", "vwap", "macd"];
const INDICATOR_LIMIT = 12;
const OVERLAY_LIMIT = 5;
const FOUND_STOCKS = 6;

export interface IndicatorChoices {
  value: Indicator[]; onChange: (next: Indicator[]) => void;
  /** 지수와 견주기(FE-CHART-23). 주지 않으면 지수 묶음을 두지 않는다. */
  compare?: { value: Compare; onChange: (next: Compare) => void };
  /** 겹쳐 그릴 종목을 두는 차트의 종목(FE-CHART-25). 주지 않으면 종목 묶음을 두지 않는다. */
  code?: string;
  /** 내 차트 전략을 보일지(FE-RUN-03). */
  programs?: boolean;
}

type Item =
  | { type: "indicator"; id: string }
  | { type: "kind"; kind: IndicatorKind }
  | { type: "index"; code: IndexCode }
  | { type: "stock"; code: string }
  | { type: "program"; id: number };
type Sector = "indicator" | "index" | "stock" | "program";
const keyOf = (item: Item): string => `${item.type}:${"id" in item ? item.id : "kind" in item ? item.kind : item.code}`;

const matches = (text: string, query: string) => !query || text.toLowerCase().includes(query);

export function ColorPicker({ value, onChange, label }: { value: ColorName; onChange: (color: ColorName) => void; label: string }) {
  return (
    <PopoverButton label={`${label} 색 고르기`} buttonClass="color-dot" className="color-menu" button={<i style={{ background: resolveColor(value) }} />}>
      {(close) => COLOR_NAMES.map((name) => (
        <button key={name} type="button" aria-label={LINE_COLORS[name].label} title={LINE_COLORS[name].label} aria-pressed={name === value} className="color-dot" onClick={() => { onChange(name); close(); }}><i style={{ background: resolveColor(name) }} /></button>
      ))}
    </PopoverButton>
  );
}

export function IndicatorButton({ label = "지표", buttonClass = "toolbar-button", ...choices }: IndicatorChoices & { label?: ReactNode; buttonClass?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className={classes(buttonClass, open && "active")} aria-haspopup="dialog" aria-expanded={open} aria-label="지표 고르기" onClick={() => setOpen(true)}>{label}</button>
      {open && <Dialog title="지표" width={840} onClose={() => setOpen(false)}><IndicatorChooser {...choices} onClose={() => setOpen(false)} /></Dialog>}
    </>
  );
}

function useFoundStocks(query: string, skip: string[]): Stock[] {
  const [asked, setAsked] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setAsked(query), 200);
    return () => clearTimeout(timer);
  }, [query]);
  const found = useQuery<{ stocks: Stock[] }>(
    asked ? withParams("/api/stocks/search", { q: asked, limit: FOUND_STOCKS }) : null,
    async () => {
      const result = await api.get<{ stocks: Stock[] }>("/api/stocks/search", { q: asked, limit: FOUND_STOCKS });
      rememberStocks(result.stocks);
      return result;
    },
    { fresh: 10_000 },
  );
  return asked && asked === query ? (found.data?.stocks ?? []).filter((stock) => !skip.includes(stock.code)) : [];
}

function useOverlayAdd(code: string) {
  const [overlays, setOverlays] = useOverlays(code);
  const add = (picked: string) => {
    const used = new Set(overlays.map((item) => item.color));
    const color = COLOR_NAMES.find((name) => !used.has(name) && name !== "orange" && name !== "purple" && name !== "teal") ?? "yellow";
    setOverlays((now) => (now.some((item) => item.code === picked) ? now : [...now, { code: picked, kind: "line", color, on: true }]));
  };
  const pick = async (): Promise<string | null> => {
    const stock = await pickStock({ title: "겹쳐 그릴 종목 고르기", action: "겹치기", exclude: [code, ...overlays.map((item) => item.code)] });
    if (stock) add(stock.code);
    return stock?.code ?? null;
  };
  const patch = (target: string, change: Partial<OverlaySetting>) => setOverlays((now) => now.map((other) => (other.code === target ? { ...other, ...change } : other)));
  const remove = (target: string) => setOverlays((now) => now.filter((other) => other.code !== target));
  return { overlays, add, pick, patch, remove, full: overlays.length >= OVERLAY_LIMIT };
}
type Overlays = ReturnType<typeof useOverlayAdd>;

/** 내 전략 가운데 차트 전략만 고른다. 검사가 끝나지 않았으면 null이다. */
function useChartKinds(strategies: Strategy[]): Strategy[] | null {
  const [found, setFound] = useState<{ of: Strategy[]; chart: Strategy[] } | null>(null);
  useEffect(() => {
    let alive = true;
    void Promise.all(strategies.map((strategy) => checkSource(strategy.source).then((check) => check.ok && check.kind === "chart", () => false)))
      .then((kept) => alive && setFound({ of: strategies, chart: strategies.filter((_, index) => kept[index]) }));
    return () => {
      alive = false;
    };
  }, [strategies]);
  return found?.of === strategies ? found.chart : null;
}

/** 차트에 그리는 것을 고르는 창(FE-CHART-27). 왼쪽에 지표, 지수, 종목, 프로그램의 목록을 두고, 오른쪽에 고른 것의 내용을 보여 준다. */
function IndicatorChooser({ value, onChange, compare, code, programs, onClose }: IndicatorChoices & { onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const query = typed.trim().toLowerCase();
  const [closed, setClosed] = useState<Sector[]>([]);
  const [picked, setPicked] = useState<Item | null>(() => (value[0] ? { type: "indicator", id: value[0].id } : null));
  const overlays = useOverlayAdd(code ?? "");
  const user = useUser();
  const { strategies, query: list } = useStrategies();
  const charts = useChartKinds(strategies);
  const drawn = useChartStrategies();
  const found = useFoundStocks(code === undefined ? "" : query, [code ?? "", ...overlays.overlays.map((item) => item.code)]);

  const full = value.length >= INDICATOR_LIMIT;
  const add = (kind: IndicatorKind) => {
    const { length, color } = INDICATORS[kind];
    const used = new Set(value.filter((item) => item.kind !== "volume").map((item) => item.color));
    const free = used.has(color) ? COLOR_NAMES.find((name) => !used.has(name)) ?? color : color;
    const id = `${kind}-${Date.now().toString(36)}`;
    onChange([...value, { id, kind, length: length ?? 0, color: free, on: true }]);
    setPicked({ type: "indicator", id });
  };
  const patch = (id: string, change: Partial<Indicator>) => onChange(value.map((item) => (item.id === id ? { ...item, ...change } : item)));
  const hidden = value.some((item) => !item.on);
  useEffect(() => {
    if (hidden) onChange(value.map((item) => (item.on ? item : { ...item, on: true })));
  }, [hidden]);

  const onIndicators = value.filter((item) => matches(INDICATORS[item.kind].label, query));
  const kinds = (Object.keys(INDICATORS) as IndicatorKind[]).filter((kind) => !(SINGLE.includes(kind) && value.some((item) => item.kind === kind)) && matches(INDICATORS[kind].label, query));
  const indices = compare ? INDICES.filter((index) => matches(index.label, query)) : [];
  const onStocks = code === undefined ? [] : overlays.overlays.filter((item) => matches(nameOf(item.code), query) || matches(item.code, query));
  const shownPrograms = programs ? (charts ?? []).filter((strategy) => matches(strategy.name, query)) : [];

  const row = (item: Item, label: string, added: boolean, act: { run: () => void; blocked?: string | false }, note?: ReactNode, color?: string) => {
    const current = picked !== null && keyOf(picked) === keyOf(item);
    return (
      <li key={keyOf(item)} className={classes("indicator-row", current && "active", !added && "off")}>
        <button type="button" className="color-dot" aria-label={`${label} ${added ? "차트에서 빼기" : "차트에 더하기"}`} disabled={!!act.blocked} title={act.blocked || undefined} onClick={act.run}><Icon name={added ? "minus" : "plus"} size={15} /></button>
        <button type="button" className="indicator-pick" aria-current={current} onClick={() => setPicked(item)}>
          {color && <span className="color-dot"><i style={{ background: color }} /></span>}<span className="ellipsis">{label}</span>{added && !color && <i className="indicator-on" role="img" aria-label="차트에 그리는 중" />}{note}
        </button>
      </li>
    );
  };
  const plus = <Icon name="plus" size={15} />;
  const indicatorFull = full && `지표는 ${INDICATOR_LIMIT}개까지 켤 수 있어요`;
  const overlayFull = overlays.full && `종목은 ${OVERLAY_LIMIT}개까지 겹칠 수 있어요`;
  const removeIndicator = (id: string) => onChange(value.filter((other) => other.id !== id));
  const sector = (id: Sector, title: string, count: number, rows: ReactNode[], note?: ReactNode) => {
    if (query && rows.length === 0) return null;
    const open = query !== "" || !closed.includes(id);
    return (
      <section key={id}>
        <button type="button" className="indicator-sector" aria-expanded={open} onClick={() => setClosed((now) => (now.includes(id) ? now.filter((other) => other !== id) : [...now, id]))}>
          <Icon name={open ? "down" : "right"} size={14} /><b>{title}</b>{count > 0 && <small className="badge">{count}</small>}
        </button>
        {open && <ul>{rows}</ul>}
        {open && !query && note}
      </section>
    );
  };

  const sectors = [
    sector("indicator", "지표", value.length, [
      ...onIndicators.map((item) => row({ type: "indicator", id: item.id }, indicatorName(item), true, { run: () => removeIndicator(item.id) })),
      ...kinds.map((kind) => row({ type: "kind", kind }, INDICATORS[kind].label, false, { run: () => add(kind), blocked: indicatorFull })),
    ]),
    compare && sector("index", "지수", compare.value ? 1 : 0, indices.map((index) => {
      const added = compare.value === index.code;
      return row({ type: "index", code: index.code }, index.label, added, { run: () => compare.onChange(added ? null : index.code) });
    })),
    code !== undefined && sector("stock", "종목", overlays.overlays.length, [
      ...onStocks.map((item) => row({ type: "stock", code: item.code }, nameOf(item.code), true, { run: () => overlays.remove(item.code) }, undefined, resolveColor(item.color))),
      ...found.map((stock) => row({ type: "stock", code: stock.code }, stock.name, false, { run: () => overlays.add(stock.code), blocked: overlayFull }, <small className="muted">{stock.code}</small>)),
      ...(query ? [] : [
        <li key="add" className="indicator-row off"><button type="button" className="indicator-pick" disabled={overlays.full} title={overlayFull || undefined} onClick={() => void overlays.pick().then((added) => added && setPicked({ type: "stock", code: added }))}><span className="color-dot">{plus}</span><span className="ellipsis">종목 더하기</span></button></li>,
      ]),
    ]),
    programs && sector("program", "프로그램", drawn.length, shownPrograms.map((strategy) => {
      const added = drawn.some((item) => item.id === strategy.id);
      return row({ type: "program", id: strategy.id }, strategy.name, added, { run: () => (added ? turnOffChart(strategy.id) : void turnOnChart(strategy)) });
    }),
      !user ? <p className="muted small-text">로그인하면 내 차트 전략이 여기에 보여요.</p>
        : !list.data || charts === null ? <p className="muted small-text">전략을 읽는 중이에요.</p>
          : charts.length === 0 ? <p className="muted small-text">차트 전략이 아직 없어요. <Link to="/strategies/new" className="link" onClick={onClose}>전략 만들기</Link></p> : null),
  ].filter(Boolean);

  const indicator = picked?.type === "indicator" ? value.find((item) => item.id === picked.id) : undefined;
  const program = picked?.type === "program" ? strategies.find((item) => item.id === picked.id) : undefined;
  return (
    <div className="indicator-dialog">
      <div className="indicator-side">
        <input className="input" type="search" autoFocus value={typed} placeholder="지표, 지수, 종목, 프로그램 찾기" aria-label="차트에 그릴 것 찾기" onChange={(event) => setTyped(event.target.value)} />
        <div className="indicator-sectors">
          {sectors}
          {sectors.length === 0 && <p className="muted small-text">찾는 것이 없어요.</p>}
        </div>
      </div>
      <div className="indicator-detail">
        {indicator ? <IndicatorDetail key={indicator.id} item={indicator} onPatch={(change) => patch(indicator.id, change)} onRemove={() => { removeIndicator(indicator.id); setPicked(null); }} />
          : picked?.type === "kind" ? <KindDetail kind={picked.kind} full={full} onAdd={() => add(picked.kind)} />
            : picked?.type === "index" && compare ? <IndexDetail code={picked.code} compare={compare} onClose={onClose} />
              : picked?.type === "stock" && code !== undefined ? <StockDetail key={picked.code} code={picked.code} overlays={overlays} onClose={onClose} />
                : program ? <ProgramDetail key={program.id} strategy={program} on={drawn.some((item) => item.id === program.id)} onClose={onClose} />
                  : <div className="empty"><strong>왼쪽에서 하나를 골라 주세요</strong><span>고른 것의 내용과 설정이 여기에 보여요.</span></div>}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <div className="indicator-field"><span className="muted">{label}</span>{children}</div>;
}

function IndicatorDetail({ item, onPatch, onRemove }: { item: Indicator; onPatch: (change: Partial<Indicator>) => void; onRemove: () => void }) {
  const about = INDICATORS[item.kind];
  const averaged = item.kind !== "volume" || item.average !== false;
  return (
    <>
      <header><h3>{about.label}</h3><p className="soft">{about.about}.</p></header>
      {item.kind === "volume" && <Field label="평균선"><Toggle checked={averaged} label="거래량 평균선 그리기" onChange={(average) => onPatch({ average })} /></Field>}
      {averaged && <Field label={item.kind === "volume" ? "평균선 색" : "색"}><ColorPicker label={about.label} value={item.color} onChange={(color) => onPatch({ color })} /></Field>}
      {about.length !== null && averaged && (
        <Field label={item.kind === "volume" ? "평균선 봉 수" : "봉 수"}>
          <NumberField small label={`${about.label} 봉 수`} value={item.length} unit="봉" min={LENGTH_MIN} max={LENGTH_MAX} onChange={(length) => length !== null && onPatch({ length: length < LENGTH_MIN ? length : clampLength(length) })} />
        </Field>
      )}
      <footer><button type="button" className="button small danger" onClick={onRemove}>차트에서 빼기</button></footer>
    </>
  );
}

function KindDetail({ kind, full, onAdd }: { kind: IndicatorKind; full: boolean; onAdd: () => void }) {
  const about = INDICATORS[kind];
  return (
    <>
      <header><h3>{about.label}</h3><p className="soft">{about.about}.</p></header>
      {about.length !== null && <Field label="처음 봉 수"><b>{about.length}봉</b></Field>}
      {full && <p className="muted small-text">지표는 {INDICATOR_LIMIT}개까지 켤 수 있어요. 다른 지표를 빼면 더할 수 있어요.</p>}
      <footer><button type="button" className="button small primary" disabled={full} onClick={onAdd}><Icon name="plus" size={16} /> 차트에 더하기</button></footer>
    </>
  );
}

function IndexDetail({ code, compare, onClose }: { code: IndexCode; compare: NonNullable<IndicatorChoices["compare"]>; onClose: () => void }) {
  const index = useStore(marketSocket.indices).find((item) => item.name === code);
  const label = INDICES.find((item) => item.code === code)?.label ?? code;
  const counted = index?.up != null && index.down != null;
  return (
    <>
      <header>
        <h3>{label}</h3>
        <p className={classes("indicator-price", toneOf(index?.change_pct))}><strong>{number(index?.value, 2)}</strong> <span>{percent(index?.change_pct)}</span></p>
      </header>
      <dl className="kv small">
        <dt>오른 종목</dt><dd>{counted ? `${number(index.up)}개` : "–"}</dd>
        <dt>내린 종목</dt><dd>{counted ? `${number(index.down)}개` : "–"}</dd>
        <dt>거래대금</dt><dd>{shortWon(index?.value_traded)}</dd>
      </dl>
      <p className="muted small-text">차트에 더하면 보이는 첫 봉에서 종목과 같은 자리에 놓고, 그 뒤에 얼마나 다르게 움직였는지 보여 줘요. 지수는 하나만 더할 수 있어서, 다른 지수를 더하면 바뀌어요.</p>
      <footer>
        <Link to={`/index/${code}`} className="button small" onClick={onClose}>지수 차트 보기</Link>
        {compare.value === code ? <button type="button" className="button small danger" onClick={() => compare.onChange(null)}>차트에서 빼기</button>
          : <button type="button" className="button small primary" onClick={() => compare.onChange(code)}><Icon name="plus" size={16} /> 차트에 더하기</button>}
      </footer>
    </>
  );
}

function StockDetail({ code, overlays, onClose }: { code: string; overlays: Overlays; onClose: () => void }) {
  const stock = useLiveStock(code);
  const detail = useStockDetail(code).data;
  const item = overlays.overlays.find((other) => other.code === code);
  const themes = detail?.themes;
  return (
    <>
      <header>
        <StockName code={code} name={stock?.name} market={stock?.market} size={36} sub={<>{marketLabel(stock?.market)} {code}</>} />
        <p className={classes("indicator-price", toneOf(stock?.change_pct))}><strong>{number(stock?.price)}<small>원</small></strong> <span>{percent(stock?.change_pct)}</span></p>
      </header>
      <dl className="kv small">
        <dt>거래대금</dt><dd>{shortWon(stock?.value)}</dd>
        <dt>거래량</dt><dd>{stock?.volume == null ? "–" : `${short(stock.volume)}주`}</dd>
        <dt>업종</dt><dd>{detail?.company?.sector ?? "–"}</dd>
      </dl>
      <div className="indicator-themes">
        <span className="muted">테마</span>
        {themes === undefined ? <Skeleton rows={1} height={20} /> : themes === null ? <span className="muted small-text">이 종목의 테마를 아직 몰라요.</span>
          : themes.length === 0 ? <span className="muted small-text">이 종목이 든 테마가 없어요.</span>
            : <span className="chip-row">{themes.map((theme) => <span key={theme.id} className="badge">{theme.name}</span>)}</span>}
      </div>
      {item && <Field label="선 색"><ColorPicker label="선" value={item.color} onChange={(color) => overlays.patch(code, { color })} /></Field>}
      {!item && overlays.full && <p className="muted small-text">종목은 {OVERLAY_LIMIT}개까지 겹칠 수 있어요. 다른 종목을 빼면 더할 수 있어요.</p>}
      <footer>
        <Link to={`/stock/${code}`} className="button small" onClick={onClose}>종목 화면으로 가기</Link>
        {item ? <button type="button" className="button small danger" onClick={() => overlays.remove(code)}>차트에서 빼기</button>
          : <button type="button" className="button small primary" disabled={overlays.full} onClick={() => overlays.add(code)}><Icon name="plus" size={16} /> 차트에 겹쳐 그리기</button>}
      </footer>
    </>
  );
}

function ProgramDetail({ strategy, on, onClose }: { strategy: Strategy; on: boolean; onClose: () => void }) {
  return (
    <>
      <header><h3 className="ellipsis">{strategy.name}</h3><p className="soft">차트 전략이에요. 차트에 그리기만 하고 주문은 내지 않아요.</p></header>
      <Suspense fallback={<Skeleton rows={5} />}><CodeView source={strategy.source} className="indicator-code" /></Suspense>
      <footer>
        <Link to={`/strategies/${strategy.id}`} className="button small" onClick={onClose}>전략 화면에서 열기</Link>
        {on ? <button type="button" className="button small danger" onClick={() => turnOffChart(strategy.id)}>차트에서 빼기</button>
          : <button type="button" className="button small primary" onClick={() => void turnOnChart(strategy)}><Icon name="plus" size={16} /> 차트에 더하기</button>}
      </footer>
    </>
  );
}

/** 멀티차트의 칸에서 그 칸에 겹쳐 그릴 종목을 고른다(FE-CHART-25). */
export function OverlayEditor({ code }: { code: string }) {
  const { overlays, patch, remove, pick, full } = useOverlayAdd(code);
  return (
    <div className="overlay-editor">
      <p className="muted small-text">종목마다 제 높이에 맞춰 선으로 그려요. 축의 흐린 숫자가 그 종목의 값이에요.</p>
      <ul>
        {overlays.map((item) => (
          <li key={item.code}>
            <ColorPicker label="선" value={item.color} onChange={(color) => patch(item.code, { color })} />
            <span className="grow"><StockName code={item.code} size={26} /></span>
            <button type="button" className="icon-button" aria-label="빼기" onClick={() => remove(item.code)}><Icon name="close" size={16} /></button>
          </li>
        ))}
        {overlays.length === 0 && <li className="muted">겹쳐 그리는 종목이 없어요</li>}
      </ul>
      <button type="button" className="button small" disabled={full} onClick={() => void pick()}><Icon name="plus" size={16} /> 종목 더하기</button>
    </div>
  );
}
