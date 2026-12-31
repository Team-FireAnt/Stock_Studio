import type { ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { StockName } from "@/components/stock";
import { classes, NumberField, PopoverButton, Toggle } from "@/components/ui";
import { intervalLabel, isIntraday, MINUTE_INTERVALS, minutesOf } from "@/lib/intervals";
import { readSaved, useStore, writeSaved } from "@/lib/store";
import type { ChartInterval, Interval } from "@/lib/types";
import { pickStock } from "@/shell/StockSearch";
import { clampLength, INDICATORS, LENGTH_MAX, LENGTH_MIN, type Indicator, type IndicatorKind } from "@/vm/indicators";
import { COLOR_NAMES, LINE_COLORS, resolveColor, type ColorName } from "./colors";
import type { CandleKind } from "./model";
import { useOverlays } from "./MarketChart";
import { chartSettings, patchChart, type ChartSettings } from "./settings";

/** 일 주 월 년, 분봉 고르기, 틱. */
export function IntervalPicker({ value, onChange, minutes = MINUTE_INTERVALS, tick = true, long = true }: {
  /** 여러 차트의 봉 길이가 서로 다르면 null이다. */
  value: ChartInterval | null; onChange: (interval: ChartInterval) => void; minutes?: Interval[]; tick?: boolean; long?: boolean;
}) {
  const isMinute = value !== null && minutesOf(value) !== null;
  const last = isMinute ? value : readSaved<Interval>("chart:minutes", "5m");
  const choose = (interval: ChartInterval) => {
    if (minutesOf(interval) !== null) writeSaved("chart:minutes", interval);
    onChange(interval);
  };
  return (
    <div className="segmented interval-picker" role="group" aria-label="봉 길이">
      {long && (["1d", "1w", "1mo", "1y"] as const).map((interval) => (
        <button key={interval} type="button" aria-pressed={value === interval} onClick={() => choose(interval)}>{intervalLabel(interval)}</button>
      ))}
      <PopoverButton
        label="분봉 길이 고르기" buttonClass={classes(isMinute && "active")} className="menu minute-menu"
        button={<>{intervalLabel(last)} <Icon name="down" size={12} /></>}
      >
        {(close) => minutes.map((interval) => (
          <button key={interval} type="button" className={classes("menu-item", interval === value && "active")} onClick={() => { choose(interval); close(); }}>{intervalLabel(interval)}</button>
        ))}
      </PopoverButton>
      {tick && <button type="button" aria-pressed={value === "tick"} onClick={() => choose("tick")}>틱</button>}
    </div>
  );
}

const KINDS: { id: CandleKind; label: string }[] = [{ id: "candle", label: "캔들" }, { id: "line", label: "선" }, { id: "area", label: "영역" }];

export function KindPicker({ value, onChange }: { value: CandleKind; onChange: (kind: CandleKind) => void }) {
  return (
    <PopoverButton label="봉의 모양" title="봉의 모양" buttonClass="toolbar-button square" className="menu" button={<Icon name={value} size={18} />}>
      {(close) => KINDS.map((kind) => (
        <button key={kind.id} type="button" className={classes("menu-item", kind.id === value && "active")} onClick={() => { onChange(kind.id); close(); }}><Icon name={kind.id} size={18} /> {kind.label}</button>
      ))}
    </PopoverButton>
  );
}

export function ColorPicker({ value, onChange, label }: { value: ColorName; onChange: (color: ColorName) => void; label: string }) {
  return (
    <PopoverButton label={`${label} 색 고르기`} buttonClass="color-dot" className="color-menu" button={<i style={{ background: resolveColor(value) }} />}>
      {(close) => COLOR_NAMES.map((name) => (
        <button key={name} type="button" aria-label={LINE_COLORS[name].label} title={LINE_COLORS[name].label} aria-pressed={name === value} className="color-dot" onClick={() => { onChange(name); close(); }}><i style={{ background: resolveColor(name) }} /></button>
      ))}
    </PopoverButton>
  );
}

/** 지표를 더하고 빼고, 봉 수와 색을 바꾼다(FE-CHART-16). */
export function IndicatorEditor({ value, onChange }: { value: Indicator[]; onChange: (next: Indicator[]) => void }) {
  const patch = (id: string, change: Partial<Indicator>) => onChange(value.map((item) => (item.id === id ? { ...item, ...change } : item)));
  const add = (kind: IndicatorKind) => {
    const { length, color } = INDICATORS[kind];
    const used = new Set(value.filter((item) => item.kind !== "volume").map((item) => item.color));
    const free = used.has(color) ? COLOR_NAMES.find((name) => !used.has(name)) ?? color : color;
    onChange([...value, { id: `${kind}-${Date.now().toString(36)}`, kind, length: length ?? 0, color: free, on: true }]);
  };
  const single: IndicatorKind[] = ["volume", "vwap", "macd"];
  const addable = (Object.keys(INDICATORS) as IndicatorKind[]).filter((kind) => !(single.includes(kind) && value.some((item) => item.kind === kind)));
  return (
    <div className="indicator-editor">
      <h3>지표</h3>
      <ul>
        {value.map((item) => (
          <li key={item.id} className={classes(!item.on && "off")}>
            <ColorPicker label={INDICATORS[item.kind].label} value={item.color} onChange={(color) => patch(item.id, { color })} />
            <button type="button" className="grow indicator-name" aria-pressed={item.on} title={item.on ? "눌러서 감추기" : "눌러서 보이기"} onClick={() => patch(item.id, { on: !item.on })}>{INDICATORS[item.kind].label}</button>
            {INDICATORS[item.kind].length !== null && (
              <NumberField small label={`${INDICATORS[item.kind].label} 봉 수`} value={item.length} unit="봉" min={LENGTH_MIN} max={LENGTH_MAX} onChange={(length) => length !== null && patch(item.id, { length: length < LENGTH_MIN ? length : clampLength(length) })} />
            )}
            <button type="button" className="icon-button" aria-label={`${INDICATORS[item.kind].label} 빼기`} onClick={() => onChange(value.filter((other) => other.id !== item.id))}><Icon name="close" size={16} /></button>
          </li>
        ))}
        {value.length === 0 && <li className="muted">켜 둔 지표가 없어요</li>}
      </ul>
      {addable.length > 0 && value.length < 12 && (
        <>
          <h4>지표 더하기</h4>
          <div className="chip-row">{addable.map((kind) => <button key={kind} type="button" className="chip small" title={INDICATORS[kind].about} onClick={() => add(kind)}>{INDICATORS[kind].label}</button>)}</div>
        </>
      )}
    </div>
  );
}

export function IndicatorButton({ value, onChange, label = "지표", buttonClass = "toolbar-button" }: { value: Indicator[]; onChange: (next: Indicator[]) => void; label?: ReactNode; buttonClass?: string }) {
  return <PopoverButton label="지표 고르기" buttonClass={buttonClass} width={352} button={label}>{() => <IndicatorEditor value={value} onChange={onChange} />}</PopoverButton>;
}

const OVERLAY_LIMIT = 5;

export function OverlayButton({ code, label = "겹치기" }: { code: string; label?: string }) {
  const on = useOverlays(code)[0].filter((item) => item.on).length;
  return (
    <PopoverButton label="다른 종목 겹쳐 그리기" buttonClass="toolbar-button" width={352} button={on ? `${label} ${on}` : label}>
      {() => <div className="indicator-editor"><h3>겹쳐 그리는 종목</h3><OverlayEditor code={code} /></div>}
    </PopoverButton>
  );
}

/** 다른 종목을 지표처럼 겹쳐 그린다(FE-CHART-25). */
export function OverlayEditor({ code }: { code: string }) {
  const [overlays, setOverlays] = useOverlays(code);
  const add = async () => {
    const stock = await pickStock({ title: "겹쳐 그릴 종목 고르기", action: "겹치기", exclude: [code, ...overlays.map((item) => item.code)] });
    if (!stock) return;
    const used = new Set(overlays.map((item) => item.color));
    const color = COLOR_NAMES.find((name) => !used.has(name) && name !== "orange" && name !== "purple" && name !== "teal") ?? "yellow";
    setOverlays((now) => [...now, { code: stock.code, kind: "line", color, on: true }]);
  };
  return (
    <div className="overlay-editor">
      <p className="muted small-text">같은 가격 축에 그려요. 가격대가 많이 다르면 한쪽이 납작해 보여요.</p>
      <ul>
        {overlays.map((item) => {
          const patch = (change: Partial<typeof item>) => setOverlays((now) => now.map((other) => (other.code === item.code ? { ...other, ...change } : other)));
          return (
            <li key={item.code} className={classes(!item.on && "off")}>
              {item.kind === "line" ? <ColorPicker label="선" value={item.color} onChange={(color) => patch({ color })} /> : <span className="color-dot"><Icon name="candle" size={16} /></span>}
              <span className="grow"><StockName code={item.code} size={26} /></span>
              <button type="button" className="text-button" onClick={() => patch({ kind: item.kind === "line" ? "candle" : "line" })}>{item.kind === "line" ? "캔들로" : "선으로"}</button>
              <Toggle checked={item.on} label="보이기" onChange={(next) => patch({ on: next })} />
              <button type="button" className="icon-button" aria-label="빼기" onClick={() => setOverlays((now) => now.filter((other) => other.code !== item.code))}><Icon name="close" size={16} /></button>
            </li>
          );
        })}
        {overlays.length === 0 && <li className="muted">겹쳐 그리는 종목이 없어요</li>}
      </ul>
      <button type="button" className="button small" disabled={overlays.length >= OVERLAY_LIMIT} onClick={() => void add()}><Icon name="plus" size={16} /> 종목 더하기</button>
    </div>
  );
}

/** 차트 위의 도구 줄. */
export function ChartToolbar({ code, interval, onInterval, children, overlay = true }: {
  code: string; interval: ChartInterval; onInterval: (interval: ChartInterval) => void; children?: ReactNode; overlay?: boolean;
}) {
  const settings = useStore(chartSettings);
  return (
    <div className="chart-toolbar">
      <IntervalPicker value={interval} onChange={onInterval} />
      {interval !== "tick" && <KindPicker value={settings.kind} onChange={(kind) => patchChart({ kind })} />}
      <IndicatorButton value={settings.indicators} onChange={(indicators) => patchChart({ indicators })} />
      {interval !== "tick" && <CompareButton settings={settings} />}
      {overlay && <OverlayButton code={code} />}
      {isIntraday(interval) && interval !== "tick" && (
        <button type="button" className="toolbar-button" aria-pressed={settings.extended} title="장 시작 전(08:00~09:00)과 장 마감 뒤(15:40~20:00)의 봉" onClick={() => patchChart({ extended: !settings.extended })}>장 전후</button>
      )}
      <span className="grow" />
      {children}
      <button type="button" className="toolbar-button" aria-pressed={settings.legend} title="차트 위의 값 보이기" onClick={() => patchChart({ legend: !settings.legend })}>범례</button>
    </div>
  );
}

function CompareButton({ settings }: { settings: ChartSettings }) {
  return (
    <PopoverButton label="지수와 견주기" buttonClass={classes("toolbar-button", settings.compare && "on")} className="menu" button={settings.compare === "KOSDAQ" ? "코스닥" : "코스피"}>
      {(close) => (
        <>
          {([["KOSPI", "코스피와 견주기"], ["KOSDAQ", "코스닥과 견주기"], [null, "견주지 않기"]] as const).map(([value, label]) => (
            <button key={label} type="button" className={classes("menu-item", settings.compare === value && "active")} onClick={() => { patchChart({ compare: value }); close(); }}>{label}</button>
          ))}
          <p className="menu-note">보이는 첫 봉에서 같은 자리에 놓고, 그 뒤에 얼마나 다르게 움직였는지 봐요.</p>
        </>
      )}
    </PopoverButton>
  );
}
