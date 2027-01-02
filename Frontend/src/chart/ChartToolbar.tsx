import { useState, type ReactNode } from "react";
import { Icon } from "@/components/Icon";
import { classes, Popover, PopoverButton } from "@/components/ui";
import { intervalLabel, MINUTE_INTERVALS, minutesOf } from "@/lib/intervals";
import { readSaved, useStore, writeSaved } from "@/lib/store";
import type { ChartInterval, Interval } from "@/lib/types";
import { IndicatorButton } from "./IndicatorDialog";
import type { CandleKind } from "./model";
import { chartSettings, patchChart } from "./settings";

export { ColorPicker, IndicatorButton, OverlayEditor } from "./IndicatorDialog";

/** 일 주 월 년, 분봉, 틱. 분봉은 한 번 누르면 마지막에 고른 분봉으로 가고, 분봉을 보는 중에 또 누르면 길이를 고른다. */
export function IntervalPicker({ value, onChange, minutes = MINUTE_INTERVALS, tick = true, long = true }: {
  /** 여러 차트의 봉 길이가 서로 다르면 null이다. */
  value: ChartInterval | null; onChange: (interval: ChartInterval) => void; minutes?: Interval[]; tick?: boolean; long?: boolean;
}) {
  const isMinute = value !== null && minutesOf(value) !== null;
  const last = isMinute ? value : readSaved<Interval>("chart:minutes", "5m");
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const choose = (interval: ChartInterval) => {
    if (minutesOf(interval) !== null) writeSaved("chart:minutes", interval);
    onChange(interval);
  };
  return (
    <div className="segmented interval-picker" role="group" aria-label="봉 길이">
      {long && (["1d", "1w", "1mo", "1y"] as const).map((interval) => (
        <button key={interval} type="button" aria-pressed={value === interval} onClick={() => choose(interval)}>{intervalLabel(interval)}</button>
      ))}
      <button
        ref={setAnchor} type="button" className={classes(isMinute && "active")} aria-pressed={isMinute} aria-haspopup="dialog" aria-expanded={open}
        aria-label={isMinute ? `${intervalLabel(last)}. 눌러서 분봉 길이 고르기` : `${intervalLabel(last)}으로 보기`}
        title={isMinute ? "분봉 길이 고르기" : undefined}
        onClick={() => (isMinute ? setOpen((now) => !now) : choose(last))}
      >
        {intervalLabel(last)} <Icon name="down" size={12} />
      </button>
      {open && (
        <Popover anchor={anchor} onClose={() => setOpen(false)} className="menu minute-menu" label="분봉 길이 고르기">
          {minutes.map((interval) => (
            <button key={interval} type="button" className={classes("menu-item", interval === value && "active")} onClick={() => { choose(interval); setOpen(false); }}>{intervalLabel(interval)}</button>
          ))}
        </Popover>
      )}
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

/** 차트 위의 도구 줄. 지수와 견주기, 종목 겹치기, 차트 전략은 지표 안에 있다(FE-CHART-27). */
export function ChartToolbar({ code, interval, onInterval, children }: {
  code: string; interval: ChartInterval; onInterval: (interval: ChartInterval) => void; children?: ReactNode;
}) {
  const settings = useStore(chartSettings);
  return (
    <div className="chart-toolbar">
      <IntervalPicker value={interval} onChange={onInterval} />
      {interval !== "tick" && <KindPicker value={settings.kind} onChange={(kind) => patchChart({ kind })} />}
      <IndicatorButton
        value={settings.indicators} onChange={(indicators) => patchChart({ indicators })} code={code} programs
        compare={interval === "tick" ? undefined : { value: settings.compare, onChange: (compare) => patchChart({ compare }) }}
      />
      <span className="grow" />
      {children}
      <button type="button" className="toolbar-button" aria-pressed={settings.legend} title="차트 위의 값 보이기" onClick={() => patchChart({ legend: !settings.legend })}>범례</button>
    </div>
  );
}
