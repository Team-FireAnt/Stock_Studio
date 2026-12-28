import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { Epoch } from '../../api/types';
import { gridValues } from '../../chart/scale';
import { hm, kstEpoch, num } from '../../format';
import { cx } from '../../ui';
import styles from './MinuteChart.module.css';
import { axisTo, delayTop, everyMinute, type Gap, type Minute, type Spot } from './quality';

export interface MinuteChartProps {
  day: string;
  minutes: readonly Minute[];
  /** 정규장에 체결이 없던 시간. 바탕을 칠한다 */
  gaps: readonly Gap[];
}

/** 전략은 봉이 끝나고 이만큼(초) 기다렸다가 판단한다. 서버의 GRACE_S 와 같다 */
const WAIT = 2;

const LEFT = 56;
const RIGHT = 20;
/** 칸 위에 이름을 적는 자리. 앞 칸의 눈금과 겹치지 않게 아래쪽에 붙인다 */
const HEAD = 48;
/** 좁은 화면에서는 선의 이름이 둘째 줄로 넘어가므로 자리를 더 둔다 */
const NARROW = 560;
const MORE_HEAD = 22;
const TITLE = 18;
const FOOT = 26;

interface Line {
  name: string;
  look: string;
  value: (s: Spot) => number | null;
  text: (v: number) => string;
}
interface Plot {
  title: string;
  height: number;
  top: number;
  step: number;
  /** 눈금에 붙이는 단위 */
  unit: string;
  lines: Line[];
  /** 아래를 옅게 칠할지. 선이 하나일 때만 */
  area?: boolean;
  mark?: { at: number; text: string };
}

const seconds = (v: number) => `${v.toFixed(v < 10 ? 2 : 1)}초`;

/** 1분마다의 기록. 세 칸이 시간축과 십자선을 함께 쓴다 */
export function MinuteChart({ day, minutes, gaps }: MinuteChartProps) {
  const [box, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const spots = useMemo(() => everyMinute(minutes), [minutes]);
  const plots = useMemo(() => plotsOf(minutes), [minutes]);

  const first = spots[0]!.t;
  // 정규장은 언제나 다 보이게 하고, 체결이 더 있으면 그만큼 넓힌다
  const from = Math.min(kstEpoch(day, '09:00'), first);
  const to = Math.max(kstEpoch(day, '15:30'), spots.at(-1)!.t + 60);
  const right = width - RIGHT;
  const x = (t: Epoch) => LEFT + ((t - from) / (to - from)) * (right - LEFT);
  const headOf = (p: Plot) => HEAD + (width < NARROW && p.lines.length > 1 ? MORE_HEAD : 0);
  const height = plots.reduce((sum, p) => sum + headOf(p) + p.height, 0) + FOOT;
  const shown = at === null ? null : spots[at]!;

  function follow(e: PointerEvent<SVGSVGElement>) {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    const t = from + ((px - LEFT) / (right - LEFT)) * (to - from);
    setAt(Math.max(0, Math.min(spots.length - 1, Math.floor((t - first) / 60))));
  }
  function onKey(e: KeyboardEvent) {
    const last = spots.length - 1;
    const now = at ?? last;
    const jump = e.shiftKey ? 10 : 1;
    const next = { ArrowLeft: now - jump, ArrowRight: now + jump, Home: 0, End: last }[e.key];
    if (e.key === 'Escape') setAt(null);
    else if (next !== undefined) setAt(Math.max(0, Math.min(last, next)));
    else return;
    e.preventDefault();
  }

  let edge = 0;
  return (
    <div
      ref={box} className={styles.chart} style={{ height }} tabIndex={0} role="group"
      aria-label="1분마다 받은 체결, 가장 바쁜 1초, 도착까지 걸린 시간. 좌우 화살표로 시각을 옮겨요."
      onKeyDown={onKey} onBlur={() => setAt(null)}
    >
      {width > 0 && (
        <svg
          width={width} height={height} aria-hidden
          onPointerMove={follow} onPointerDown={follow} onPointerLeave={() => setAt(null)}
        >
          {plots.map((p) => {
            const start = edge + headOf(p);
            edge = start + p.height;
            const y = (v: number) => start + p.height - (Math.min(v, p.top) / p.top) * p.height;
            return (
              <g key={p.title}>
                {gaps.map((g) => (
                  <rect key={g.from} x={x(g.from)} width={x(g.to) - x(g.from)} y={start} height={p.height} className={styles.gap} />
                ))}
                {gridValues({ min: 0, max: p.top }, p.step).map((v) => (
                  <g key={v}>
                    <line x1={LEFT} x2={right} y1={y(v)} y2={y(v)} className={v === 0 ? styles.zero : styles.grid} />
                    <text x={LEFT - 8} y={y(v) + 4} textAnchor="end">{num(v)}{v === p.top && p.unit}</text>
                  </g>
                ))}
                {p.mark && <line x1={LEFT} x2={right} y1={y(p.mark.at)} y2={y(p.mark.at)} className={styles.mark} />}
                {shown && <path d={`M${x(shown.t)} ${start}v${p.height}`} className={styles.cross} />}
                {p.lines.map((l) => (
                  <g key={l.name} className={l.look}>
                    {p.area && <path d={`${path(spots, l, p.top, x, y)}V${y(0)}H${x(first)}Z`} className={styles.area} />}
                    <path d={path(spots, l, p.top, x, y)} className={styles.line} />
                    {spots.map((s) => over(l.value(s), p.top) && <Over key={s.t} x={x(s.t)} y={start} />)}
                    {shown && l.value(shown) !== null && (
                      <circle cx={x(shown.t)} cy={y(l.value(shown)!)} r={4} className={styles.dot} />
                    )}
                  </g>
                ))}
              </g>
            );
          })}
          {hoursIn(from, to, right - LEFT).map((t) => (
            <text key={t} x={x(t)} y={height - 7} textAnchor="middle">{hm(t)}</text>
          ))}
        </svg>
      )}
      {plots.map((p, i) => (
        <p
          key={p.title} className={styles.title}
          style={{ top: plots.slice(0, i).reduce((sum, before) => sum + headOf(before) + before.height, TITLE) }}
        >
          <strong>{p.title}</strong>
          {i === 0 && gaps.length > 0 && <span><i className={styles.gapKey} />정규장인데 체결이 없던 시간</span>}
          {p.lines.length > 1 && p.lines.map((l) => <span key={l.name}><Swatch look={l.look} />{l.name}</span>)}
          {p.mark && <span><Swatch look={styles.mark!} />{p.mark.text}</span>}
          {p.lines.map((l) => spots.some((s) => over(l.value(s), p.top)) && (
            <span key={l.name}>
              <svg width={8} height={8} aria-hidden className={l.look}><Over x={4} y={7} /></svg>
              {l.name}가 {p.top}{p.unit}를 넘은 분
            </span>
          ))}
        </p>
      ))}
      {shown && <Tip spot={shown} plots={plots} x={x(shown.t)} width={width} />}
    </div>
  );
}

function plotsOf(minutes: readonly Minute[]): Plot[] {
  const most = (pick: (m: Minute) => number) => minutes.reduce((top, m) => Math.max(top, pick(m)), 0);
  const count = (unit: string) => (v: number) => `${num(v)}${unit}`;
  return [
    {
      title: '1분에 받은 체결', height: 150, unit: '건', area: true, ...axisTo(most((m) => m.trades), 4),
      lines: [{ name: '받은 체결', look: styles.main!, value: (s) => s.trades, text: count('건') }],
    },
    {
      title: '그 1분에서 가장 바쁜 1초', height: 90, unit: '건', area: true, ...axisTo(most((m) => m.peak_per_s), 3),
      lines: [{ name: '가장 바쁜 1초', look: styles.main!, value: (s) => s.peak, text: count('건') }],
    },
    {
      title: '도착까지 걸린 시간', height: 130, unit: '초', ...axisTo(delayTop(minutes, WAIT), 4),
      mark: { at: WAIT, text: '전략이 기다리는 2초' },
      lines: [
        { name: '느린 1%', look: styles.slow!, value: (s) => s.slow, text: seconds },
        { name: '중간값', look: styles.main!, value: (s) => s.median, text: seconds },
      ],
    },
  ];
}

const over = (v: number | null, top: number) => v !== null && v > top;

/** 모르는 값에서 끊기는 선. 축을 넘는 값은 건너뛴다. 그 자리에는 세모를 따로 그린다 */
function path(
  spots: readonly Spot[], { value }: Line, top: number, x: (t: Epoch) => number, y: (v: number) => number,
): string {
  let pen = 'M';
  let out = '';
  for (const s of spots) {
    const v = value(s);
    if (v === null) pen = 'M';
    else if (!over(v, top)) {
      out += `${pen}${x(s.t).toFixed(1)} ${y(v).toFixed(1)}`;
      pen = 'L';
    }
  }
  return out;
}

/** 축을 넘은 값이 있던 분. 값은 십자선에서 읽는다 */
const Over = ({ x, y }: { x: number; y: number }) => <path d={`M${x} ${y - 6}l3 5h-6z`} className={styles.over} />;

/** 겹치지 않을 만큼의 정시 */
function hoursIn(from: Epoch, to: Epoch, room: number): Epoch[] {
  const every = [1, 2, 3, 4, 6].find((h) => (room / ((to - from) / 3_600)) * h >= 52) ?? 6;
  const out: Epoch[] = [];
  for (let t = Math.ceil(from / 3_600) * 3_600; t <= to; t += every * 3_600) out.push(t);
  return out;
}

function Tip({ spot, plots, x, width }: { spot: Spot; plots: Plot[]; x: number; width: number }) {
  const place = x > width / 2 ? { right: width - x + 14 } : { left: x + 14 };
  return (
    <div className={styles.tip} style={place} aria-live="polite">
      <p>{hm(spot.t)}</p>
      {plots.flatMap((p) => p.lines).map((l) => {
        const v = l.value(spot);
        return (
          <p key={l.name}>
            <Swatch look={l.look} />
            <b>{v === null ? '체결 없음' : l.text(v)}</b>
            <span>{l.name}</span>
          </p>
        );
      })}
    </div>
  );
}

const Swatch = ({ look }: { look: string }) => (
  <svg width={16} height={8} aria-hidden className={look}>
    <line x1={1} x2={15} y1={4} y2={4} className={cx(look !== styles.mark && styles.line)} />
  </svg>
);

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
