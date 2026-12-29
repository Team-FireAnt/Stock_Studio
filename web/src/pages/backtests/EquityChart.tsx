import { useCallback, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { Trade } from '../../api/types';
import { gridValues, niceStep, placeLabels } from '../../chart/scale';
import { hm, md, mdhm, num, pct, won } from '../../format';
import { averagePrice, EXIT } from '../../parts/trades';
import { cx, dirClass } from '../../ui';
import {
  fallLine, heightAt, lastBy, lineOf, marksOf, nearest, type Axis, type Fall, type Line, type Mark, type Point,
} from './curve';
import s from './EquityChart.module.css';
import { fitView, isWhole, panView, pinchView, recentView, sameView, valuesIn, zoomView, type View } from './view';

export interface EquityChartProps {
  axis: Axis;
  /** 이 백테스트의 이름. "내 전략", "이번" */
  name: string;
  points: readonly Point[];
  /** 최대 낙폭. 주면 곡선 아래에 낙폭 칸을 둔다 */
  mdd?: Fall;
  /** 함께 그릴 다른 백테스트 */
  other?: { name: string; points: readonly Point[] };
  trades?: readonly Trade[];
  selected?: number | null;
  /** 사고판 표시를 눌렀을 때 */
  onSelect?: (trade: Trade) => void;
}

const TOP = 16;
const PLOT = 220;
const GAP = 22;
const FALL = 52;
const LABELS = 24;
const LEFT = 52;
/** 선 끝에 이름을 적는 자리. 좁은 화면에서는 범례만 둔다 */
const NAMES = { alone: 116, compared: 148 };
const NARROW = 560;
/** 이보다 가까운 표시는 하나로 모은다(px) */
const CLOSE = 11;
/** 이만큼(px) 움직여야 끈 것으로 본다. 덜 움직였으면 누른 것이다 */
const DRAG = 4;
/** 키로 한 번에 확대하는 배율 */
const STEP = 1.5;

/**
 * 자산 곡선. 거래일을 같은 폭으로 이어 붙이고, 모두 시작한 때와 견준 퍼센트로 그려 축이 하나다.
 * 처음에는 마지막 며칠을 보여 주고, 휠로 확대하고 축소하며 끌어서 옮긴다. 두 번 누르면 처음으로 돌아간다. 세로축은 보이는 구간의 값에 맞춘다.
 */
export function EquityChart({ axis, name, points, mdd, other, trades = [], selected = null, onSelect }: EquityChartProps) {
  const [box, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const [zoomed, setZoomed] = useState<View | null>(null);
  const clip = useId();
  const svg = useRef<SVGSVGElement | null>(null);
  const drag = useRef<{ x: number; view: View; moved: boolean } | null>(null);
  /** 화면에 닿아 있는 손가락들의 가로 자리(px) */
  const fingers = useRef(new Map<number, number>());

  const lines = useMemo(() => ({
    mine: lineOf(points, (p) => p.pct), fall: mdd ? fallLine(points, axis, mdd) : [], market: lineOf(points, (p) => p.index),
  }), [points, axis, mdd]);
  const rival = useMemo(() => other && lineOf(other.points, (p) => p.pct), [other]);

  const right = width - (width < NARROW ? 14 : other ? NAMES.compared : NAMES.alone);
  // 건드리기 전에는 마지막 며칠을 본다. 더 앞은 끌거나 축소해서 본다
  const view = fitView(zoomed ?? recentView(axis.end), axis.end);
  const whole = isWhole(view, axis.end);
  const scale = (right - LEFT) / (view.to - view.from);
  const x = (v: number) => LEFT + (v - view.from) * scale;
  const shown = (v: number) => v >= view.from && v <= view.to;
  const marks = useMemo(() => (scale > 0 ? marksOf(trades, axis, CLOSE / scale) : []), [trades, axis, scale]);

  const all = [lines.mine, lines.market, rival ?? []].flatMap((l) => valuesIn(l, view));
  if (whole) all.push(0); // 전체를 볼 때는 시작한 때(0%)가 언제나 보인다
  const low = Math.min(...all);
  const high = Math.max(...all, low + 0.5); // 거의 움직이지 않은 곡선이 크게 출렁인 것처럼 보이지 않게 한다
  const step = niceStep(high - low, 4);
  const digits = step < 0.1 ? 2 : step < 1 ? 1 : 0;
  // 표시가 선의 위아래에 붙으므로 그만큼 비워 둔다
  const y = (v: number) => TOP + 16 + ((high - v) / (high - low)) * (PLOT - 32);
  const deepest = Math.min(0, ...valuesIn(lines.fall, view));
  const foot = TOP + PLOT + GAP;
  const yFall = (v: number) => foot + (deepest ? (v / deepest) * (FALL - 16) : 0);
  const height = mdd ? foot + FALL + LABELS : TOP + PLOT + LABELS;

  const point = at === null || !shown(points[at]!.x) ? null : points[at]!;
  const near = point ? marks.filter((m) => Math.abs(m.x - point.x) * scale <= CLOSE) : [];

  /** 화면의 가로 자리(px)가 가리키는 축의 자리 */
  const spot = (clientX: number) => view.from + (clientX - svg.current!.getBoundingClientRect().left - LEFT) / scale;
  const zoom = (factor: number, anchor = point?.x ?? (view.from + view.to) / 2) =>
    setZoomed(zoomView(view, axis.end, factor, anchor));

  function press(e: PointerEvent<SVGSVGElement>) {
    if (e.button !== 0) return;
    if (e.pointerType === 'touch') {
      e.currentTarget.setPointerCapture(e.pointerId);
      fingers.current.set(e.pointerId, e.clientX);
    }
    if (fingers.current.size > 1) {
      drag.current = null;
      setAt(null);
      return;
    }
    drag.current = { x: e.clientX, view, moved: false };
    follow(e);
  }
  /** 두 손가락 사이가 벌어진 만큼 확대하고, 가운데가 움직인 만큼 옮긴다 */
  function pinch(e: PointerEvent<SVGSVGElement>) {
    const measure = () => {
      const [a, b] = [...fingers.current.values()] as [number, number];
      return { x: (a + b) / 2, gap: Math.max(1, Math.abs(a - b)) };
    };
    const before = measure();
    fingers.current.set(e.pointerId, e.clientX);
    const after = measure();
    setZoomed(pinchView(view, axis.end, spot(before.x), after.gap / before.gap, (after.x - before.x) / scale));
  }
  function lift(e: PointerEvent<SVGSVGElement>) {
    fingers.current.delete(e.pointerId);
    if (e.type === 'pointercancel') drag.current = null;
  }
  function follow(e: PointerEvent<SVGSVGElement>) {
    if (fingers.current.size > 1) return pinch(e);
    const held = drag.current;
    if (held && (held.moved || Math.abs(e.clientX - held.x) > DRAG)) {
      if (!held.moved) e.currentTarget.setPointerCapture(e.pointerId);
      held.moved = true;
      setAt(null);
      setZoomed(panView(held.view, axis.end, (held.x - e.clientX) / scale));
      return;
    }
    setAt(nearest(points, spot(e.clientX)));
  }
  function click() {
    const moved = drag.current?.moved;
    drag.current = null;
    if (!moved) choose();
  }

  // 휠은 화면이 내려가지 않게 막아야 해서 직접 건다. 늘 지금의 구간을 보도록 그릴 때마다 새로 적어 둔다
  const onWheel = useRef<(e: WheelEvent) => void>(() => {});
  onWheel.current = (e) => {
    if (e.metaKey) return; // Cmd+휠은 브라우저가 화면 크기를 바꾸는 데 쓴다
    const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
    const unit = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
    const next = sideways && !e.ctrlKey
      ? panView(view, axis.end, (e.deltaX * unit) / scale)
      : zoomView(view, axis.end, Math.exp(-e.deltaY * unit * (e.ctrlKey ? 0.01 : 0.0015)), spot(e.clientX));
    // 더 확대하거나 축소하거나 옮길 데가 없으면 화면이 내려가게 둔다
    if (sameView(next, view)) return;
    e.preventDefault();
    setZoomed(next);
  };
  /** 그림이 생길 때 건다. 두 손가락을 대면 브라우저가 화면을 키우지 않게 한다 */
  const hold = useCallback((el: SVGSVGElement | null) => {
    svg.current = el;
    if (!el) return;
    const wheel = (e: WheelEvent) => onWheel.current(e);
    const touch = (e: TouchEvent) => {
      if (e.touches.length > 1) e.preventDefault();
    };
    el.addEventListener('wheel', wheel, { passive: false });
    el.addEventListener('touchstart', touch, { passive: false });
    el.addEventListener('touchmove', touch, { passive: false });
    return () => {
      el.removeEventListener('wheel', wheel);
      el.removeEventListener('touchstart', touch);
      el.removeEventListener('touchmove', touch);
    };
  }, []);

  /** 겹친 표시를 여러 번 누르면 차례로 고른다 */
  function choose() {
    const found = [...new Set(near.flatMap((m) => m.trades))].sort((a, b) => a.no - b.no);
    const next = found[found.findIndex((t) => t.no === selected) + 1] ?? found[0];
    if (next) onSelect?.(next);
  }
  function onKey(e: KeyboardEvent) {
    if (e.target !== e.currentTarget) return; // 확대 버튼에서 누른 키는 버튼의 것이다
    const last = points.length - 1;
    const now = at ?? last;
    const jump = e.shiftKey ? 10 : 1;
    const to = { ArrowLeft: now - jump, ArrowRight: now + jump, Home: 0, End: last }[e.key];
    if (e.key === 'Enter') choose();
    else if (e.key === 'Escape') setAt(null);
    else if (e.key === '+' || e.key === '=') zoom(STEP);
    else if (e.key === '-') zoom(1 / STEP);
    else if (e.key === '0') setZoomed(null);
    else if (to !== undefined) {
      const next = Math.max(0, Math.min(last, to));
      const { x: px } = points[next]!;
      // 보이는 구간을 벗어나면 그 기록이 보이는 데까지만 옮긴다
      if (!shown(px)) setZoomed(panView(view, axis.end, px < view.from ? px - view.from : px - view.to));
      setAt(next);
    } else return;
    e.preventDefault();
  }

  const ends = [{ name, value: points.at(-1)!.pct, line: lines.mine, look: s.mine }];
  if (other && rival) ends.push({ name: other.name, value: other.points.at(-1)!.pct, line: rival, look: s.other });
  const market = lines.market.at(-1);
  if (market) ends.push({ name: '코스피', value: market[1], line: lines.market, look: s.market });
  const spots = placeLabels(ends.map((e) => ({ y: y(e.value), height: 18 })));

  return (
    <div
      ref={box} className={s.chart} style={{ height }} tabIndex={0} role="group"
      aria-label={`자산 곡선. ${ends.map((e) => `${e.name} ${pct(e.value)}`).join(', ')}. 좌우 화살표로 시각을 옮기고 +, - 로 확대하고 축소해요.`}
      onKeyDown={onKey} onBlur={() => setAt(null)}
    >
      {scale > 0 && (
        <svg
          ref={hold} width={width} height={height} aria-hidden data-near={(onSelect && near.length > 0) || undefined}
          data-zoomed={!whole || undefined} onDoubleClick={() => setZoomed(null)}
          onPointerMove={follow} onPointerDown={press} onPointerLeave={() => setAt(null)} onClick={click}
          onPointerUp={lift} onPointerCancel={lift}
        >
          <clipPath id={clip}><rect x={LEFT} y={0} width={Math.max(0, right - LEFT)} height={height} /></clipPath>
          {gridValues({ min: low, max: high }, step).map((v) => (
            <g key={v}>
              <line x1={LEFT} x2={right} y1={y(v)} y2={y(v)} className={v === 0 ? s.zero : s.grid} />
              <text x={LEFT - 8} y={y(v) + 4} textAnchor="end">{v === 0 ? '0%' : pct(v, digits)}</text>
            </g>
          ))}
          {timeLabels(axis, scale).filter((l) => shown(l.x)).map((l) => (
            <text key={l.x} x={x(l.x)} y={height - 7} textAnchor="middle">{l.text}</text>
          ))}

          {mdd && (
            <>
              <g clipPath={`url(#${clip})`}>
                <path d={`${path(lines.fall, x, yFall)}V${foot}H${x(lines.fall[0]?.[0] ?? 0).toFixed(1)}Z`} className={s.fallArea} />
                <path d={path(lines.fall, x, yFall)} className={s.fallLine} />
              </g>
              <line x1={LEFT} x2={right} y1={foot} y2={foot} className={s.zero} />
              <text x={LEFT - 8} y={foot + 9} textAnchor="end">낙폭</text>
              {deepest < 0 && <text x={LEFT - 8} y={foot + FALL - 12} textAnchor="end">{pct(deepest)}</text>}
              {mdd.mdd_t !== null && shown(axis.at(mdd.mdd_t)) && (
                <text
                  x={Math.min(x(axis.at(mdd.mdd_t)), right - 20)} y={foot + FALL - 2} textAnchor="middle" className={s.worst}
                >
                  {pct(mdd.mdd_pct)}
                </text>
              )}
            </>
          )}

          <g clipPath={`url(#${clip})`}>
            <path d={path(lines.market, x, y)} className={s.market} />
            {rival && <path d={path(rival, x, y)} className={s.other} />}
            <path d={path(lines.mine, x, y)} className={s.mine} />
          </g>
          {/* 선의 끝이 보이는 구간 밖이면 이름은 범례에만 있다 */}
          {ends.map((e, i) => shown(e.line.at(-1)![0]) && (
            <g key={e.name}>
              <circle cx={x(e.line.at(-1)![0])} cy={y(e.value)} r={4} className={cx(s.end, e.look)} />
              {width >= NARROW && (
                <text x={x(e.line.at(-1)![0]) + 10} y={spots[i]! + 4} className={i === 0 ? s.nameMine : s.name}>
                  {e.name} {pct(e.value)}
                </text>
              )}
            </g>
          ))}

          {marks.filter((m) => shown(m.x)).map((m) => (
            <Triangle
              key={`${m.side}${m.trades[0]!.no}`} side={m.side} x={x(m.x)} y={y(heightAt(lines.mine, m.x))}
              on={m.trades.some((t) => t.no === selected)}
            />
          ))}
          {point && (
            <>
              <path d={`M${x(point.x)} ${TOP}V${mdd ? foot + FALL : TOP + PLOT}`} className={s.cross} />
              {point.index !== null && (
                <circle cx={x(point.x)} cy={y(point.index)} r={4} className={cx(s.end, s.market)} />
              )}
              <circle cx={x(point.x)} cy={y(point.pct)} r={4.5} className={cx(s.end, s.mine)} />
            </>
          )}
        </svg>
      )}
      {point && (
        <Tip point={point} name={name} other={other && { name: other.name, point: lastBy(other.points, point.t) }}
          marks={near} x={x(point.x)} width={width} />
      )}
    </div>
  );
}

/** 표시 설명에 적는 거래의 수 */
const TIP_TRADES = 3;

function Tip({ point, name, other, marks, x, width }: {
  point: Point; name: string; other?: { name: string; point: Point | null }; marks: Mark[]; x: number; width: number;
}) {
  const deals = marks.flatMap(({ side, trades }) => trades.map((t) => ({
    key: `${side}${t.no}`,
    text: `${t.no}번 ${t.name} ${num(t.quantity)}주 ` + (side === 'buy'
      ? `${averagePrice(t.buy_price)}에 매수` : `${averagePrice(t.sell_price)}에 매도(${EXIT[t.exit]})`),
    gain: side === 'sell' ? t.pnl_pct : null,
  })));
  const place = x > width / 2 ? { right: width - x + 14 } : { left: x + 14 };
  return (
    <div className={s.tip} style={place} aria-live="polite">
      <p className={s.when}>{mdhm(point.t)}</p>
      <Row look={s.mine} value={point.pct} name={name} sub={won(point.value)} />
      {other?.point && <Row look={s.other} value={other.point.pct} name={other.name} sub={won(other.point.value)} />}
      {point.index !== null && <Row look={s.market} value={point.index} name="코스피" />}
      {!other && point.fall < 0 && <Row value={point.fall} name="가장 높았던 때보다" />}
      {deals.length > 0 && (
        <ul className={s.deals}>
          {deals.slice(0, TIP_TRADES).map(({ key, text, gain }) => (
            <li key={key}>{text}{gain !== null && <> <b className={dirClass(gain)}>{pct(gain)}</b></>}</li>
          ))}
          {deals.length > TIP_TRADES && <li>이 근처에 {deals.length - TIP_TRADES}건 더 있어요</li>}
        </ul>
      )}
    </div>
  );
}

function Row({ look, value, name, sub }: { look?: string; value: number | null; name: string; sub?: string }) {
  return (
    <p className={s.row}>
      <Swatch look={look} />
      <b className={dirClass(value)}>{pct(value)}</b>
      <span>{name}</span>
      {sub && <span className={s.sub}>{sub}</span>}
    </p>
  );
}

/** 선의 본보기. 범례와 설명 상자가 함께 쓴다 */
export const Swatch = ({ look }: { look?: string }) => (
  <svg width={18} height={8} aria-hidden className={s.swatch}>
    {look && <line x1={1} x2={17} y1={4} y2={4} className={look} />}
  </svg>
);

export function Legend({ name, other, market, trades }: { name: string; other?: string; market: boolean; trades?: boolean }) {
  return (
    <ul className={s.legend}>
      <li><Swatch look={s.mine} />{name}</li>
      {other && <li><Swatch look={s.other} />{other}</li>}
      {market && <li><Swatch look={s.market} />코스피</li>}
      {trades && (
        <>
          <li><Sample side="buy" />매수</li>
          <li><Sample side="sell" />매도</li>
        </>
      )}
    </ul>
  );
}

const Sample = ({ side }: { side: Mark['side'] }) => (
  <svg width={12} height={12} aria-hidden>
    {side === 'buy' && <path d="M6 2L11 10H1Z" className={cx(s.buy, s.on)} />}
    {side === 'sell' && <path d="M6 10L11 2H1Z" className={s.sell} />}
  </svg>
);

/** 매수는 선 아래의 채운 세모, 매도는 선 위의 빈 세모. 가격 차트의 매수·매도 표시와 채우는 법이 같다 */
function Triangle({ side, x, y, on }: { side: Mark['side']; x: number; y: number; on: boolean }) {
  const way = side === 'buy' ? 1 : -1;
  const r = on ? 6.5 : 4.5;
  const tip = y + way * 5;
  const base = tip + way * r * 1.7;
  const shape = `M${x} ${tip}L${x + r} ${base}H${x - r}Z`;
  return <path d={shape} className={cx(side === 'buy' ? s.buy : s.sell, on && s.on)} />;
}

const path = (line: Line, x: (v: number) => number, y: (v: number) => number) =>
  line.map(([a, b], i) => `${i ? 'L' : 'M'}${x(a).toFixed(1)} ${y(b).toFixed(1)}`).join('');

/** 하루가 넓게 보이면 시각을, 아니면 날짜를 적는다. 겹치는 것은 뺀다. scale 은 하루의 폭(px)이다 */
function timeLabels(axis: Axis, scale: number): { x: number; text: string }[] {
  const byHour = scale >= 300;
  const oneDay = axis.opens.length === 1;
  const all = axis.opens.flatMap((open, i) => {
    if (!byHour) return [{ x: Math.min(i + 0.5, (i + axis.end) / 2), text: md(open) }];
    // 많이 확대하면 한 시간마다로는 한 칸도 들지 않아서 10분마다 적는다
    const every = scale >= 2_100 ? 10 : 60;
    const minute = (m: number) => ({ x: i + m / 390, text: m === 0 && !oneDay ? md(open) : hm(open + m * 60) });
    return Array.from({ length: Math.floor(389 / every) + 1 }, (_, n) => minute(n * every));
  });
  const shown: typeof all = [];
  for (const label of all) {
    const last = shown.at(-1);
    if (label.x <= axis.end && (!last || (label.x - last.x) * scale >= 52)) shown.push(label);
  }
  return shown;
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const seen = new ResizeObserver(([entry]) => setWidth(Math.round(entry!.contentRect.width)));
    seen.observe(ref.current!);
    return () => seen.disconnect();
  }, []);
  return [ref, width] as const;
}
