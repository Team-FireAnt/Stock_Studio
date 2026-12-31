import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSize } from "@/components/ui";
import { useTheme } from "@/lib/settings";
import { fade, palette, resolveColor } from "./colors";
import { niceTicks } from "./scale";

export interface TimeSeries { name: string; color: string; points: [t: number, value: number][]; area?: boolean; bars?: boolean }

/**
 * 시각에 따라 바뀌는 값의 작은 그림. 체결강도, 거래 현황, 데이터 상태가 쓴다. 마우스를 올리면 그때의 값이 보인다.
 * `packed`면 장이 쉬는 시간을 비우지 않고 점을 고르게 놓는다. `marks`는 시간축에 적을 글자다.
 */
export function TimeLines({ series, label, base, format, timeText, height, zero, packed, marks }: {
  series: TimeSeries[]; label: string; base?: number; format: (value: number) => string; timeText: (t: number) => string; height?: number; zero?: boolean;
  packed?: boolean; marks?: { t: number; text: string }[];
}) {
  const [box, size] = useSize<HTMLDivElement>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const theme = useTheme();
  const times = useMemo(() => [...new Set(series.flatMap((item) => item.points.map(([t]) => t)))].sort((a, b) => a - b), [series]);
  const places = useMemo(() => (packed ? new Map(times.map((t, index) => [t, index / Math.max(1, times.length - 1)])) : null), [packed, times]);
  const from = times[0] ?? 0;
  const to = times.at(-1) ?? 1;
  const values = series.flatMap((item) => item.points.map(([, value]) => value)).concat(base ?? [], zero ? [0] : []);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const room = (high - low || Math.abs(high) || 1) * 0.1;
  const bottom = zero ? 0 : low - room;
  const top = high + room;
  const axis = 52;
  const plot = Math.max(1, size.width - axis);
  const floor = size.height - 22;
  // 막대는 양 끝의 반쪽이 잘리지 않게 안쪽으로 들인다.
  const drawn = series.filter((item) => item.bars);
  const slot = drawn.length ? (plot - 8) / Math.max(1, times.length) : 0;
  const x = useCallback((t: number) => 4 + slot / 2 + (places?.get(t) ?? (t - from) / (to - from || 1)) * (plot - 8 - slot), [from, to, plot, slot, places]);
  const y = (value: number) => 6 + (1 - (value - bottom) / (top - bottom || 1)) * (floor - 10);
  const near = hover === null || times.length === 0 ? null : times.reduce((best, t) => (Math.abs(x(t) - hover) < Math.abs(x(best) - hover) ? t : best));

  useEffect(() => {
    const element = canvas.current;
    if (!element || size.width < 60 || size.height < 40) return;
    const ratio = window.devicePixelRatio || 1;
    element.width = Math.round(size.width * ratio);
    element.height = Math.round(size.height * ratio);
    const context = element.getContext("2d");
    if (!context) return;
    const colors = palette();
    context.scale(ratio, ratio);
    context.clearRect(0, 0, size.width, size.height);
    context.font = `500 11px ${colors.font}`;
    context.textBaseline = "middle";
    context.lineWidth = 1;
    for (const tick of niceTicks({ min: bottom, max: top }, floor)) {
      const at = Math.round(y(tick)) + 0.5;
      context.strokeStyle = colors.border;
      context.beginPath();
      context.moveTo(0, at);
      context.lineTo(plot, at);
      context.stroke();
      context.fillStyle = colors.muted;
      context.fillText(format(tick), plot + 6, at);
    }
    if (base !== undefined) {
      context.strokeStyle = colors.borderStrong;
      context.setLineDash([4, 4]);
      context.beginPath();
      context.moveTo(0, y(base));
      context.lineTo(plot, y(base));
      context.stroke();
      context.setLineDash([]);
    }
    context.fillStyle = colors.muted;
    let used = -Infinity;
    for (const mark of marks ?? evenMarks(times, x, plot, timeText)) {
      const wide = context.measureText(mark.text).width;
      const left = Math.min(plot - wide, Math.max(0, x(mark.t) - wide / 2));
      if (left < used + 12) continue;
      context.fillText(mark.text, left, size.height - 9);
      used = left + wide;
    }
    for (const [order, item] of drawn.entries()) {
      const width = Math.max(1, Math.min(18, (slot * 0.7) / drawn.length));
      context.fillStyle = resolveColor(item.color);
      for (const [t, value] of item.points) {
        const left = x(t) - (drawn.length * (width + 2) - 2) / 2 + order * (width + 2);
        context.beginPath();
        context.roundRect(left, y(value), width, Math.max(1, y(Math.max(0, bottom)) - y(value)), [Math.min(4, width / 2), Math.min(4, width / 2), 0, 0]);
        context.fill();
      }
    }
    for (const item of series) {
      if (item.bars || item.points.length === 0) continue;
      const color = resolveColor(item.color);
      context.beginPath();
      item.points.forEach(([t, value], index) => (index ? context.lineTo(x(t), y(value)) : context.moveTo(x(t), y(value))));
      context.strokeStyle = color;
      context.lineWidth = 1.6;
      context.lineJoin = "round";
      context.stroke();
      if (item.area) {
        context.lineTo(x(item.points.at(-1)![0]), floor);
        context.lineTo(x(item.points[0][0]), floor);
        context.fillStyle = fade(color, 0.16);
        context.fill();
      }
    }
    if (near !== null) {
      context.strokeStyle = colors.muted;
      context.lineWidth = 1;
      context.setLineDash([3, 3]);
      context.beginPath();
      context.moveTo(Math.round(x(near)) + 0.5, 0);
      context.lineTo(Math.round(x(near)) + 0.5, floor);
      context.stroke();
      context.setLineDash([]);
    }
  });
  void theme; // 테마가 바뀌면 다시 그린다

  return (
    <div
      ref={box} className="time-lines" style={height ? { height, flex: "none" } : undefined} role="img" aria-label={label}
      onPointerMove={(event) => setHover(event.clientX - event.currentTarget.getBoundingClientRect().left)} onPointerLeave={() => setHover(null)}
    >
      <canvas ref={canvas} style={{ width: size.width, height: size.height }} />
      {near !== null && (
        <div className="time-tip" style={{ left: Math.min(Math.max(4, x(near) + 10), Math.max(4, size.width - 170)) }}>
          <span className="muted">{timeText(near)}</span>
          {series.map((item) => {
            const point = item.points.find(([t]) => t === near);
            return <span key={item.name}><i style={{ background: resolveColor(item.color) }} />{item.name} <b>{point ? format(point[1]) : "–"}</b></span>;
          })}
        </div>
      )}
    </div>
  );
}

/** 자리가 고르게 떨어진 때를 고른다. */
function evenMarks(times: number[], x: (t: number) => number, plot: number, text: (t: number) => string): { t: number; text: string }[] {
  if (times.length === 0) return [];
  const count = Math.max(2, Math.floor(plot / 90));
  const found = new Set<number>();
  let from = 0;
  for (let index = 0; index < count; index += 1) {
    const target = (index / (count - 1)) * plot;
    while (from < times.length - 1 && Math.abs(x(times[from + 1]) - target) <= Math.abs(x(times[from]) - target)) from += 1;
    found.add(times[from]);
  }
  return [...found].map((t) => ({ t, text: text(t) }));
}
