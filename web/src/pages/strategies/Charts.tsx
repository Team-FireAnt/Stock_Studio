import { useEffect, useMemo, useState } from 'react';
import type { Order, Preview, Timeframe } from '../../api/types';
import { TF_LABEL } from '../../chart';
import { isBlank } from '../../editor/cards';
import type { CompileState } from '../../editor/useCompile';
import { mdhm } from '../../format';
import { timeframeOf } from '../../parts/timeframe';
import { useLately } from '../../state/day';
import { Button, Empty, ErrorBox, Icon, IconButton, Popover, Select } from '../../ui';
import { ChartPane } from './ChartPane';
import styles from './Charts.module.css';
import { momentsOf, type Moment } from './moments';
import { followsChart, slotsOf, type Stocks } from './stocks';
import type { PreviewState } from './usePreview';
import { ViewRange } from './viewRange';

const FRAMES: readonly Timeframe[] = ['1m', '3m', '5m', '10m', '15m', '30m', '60m'];

export interface ChartsProps {
  source: string;
  compile: CompileState;
  stocks: Stocks | null;
  run: PreviewState;
  /** 차트 둘을 나란히 놓을 자리가 있는지 */
  two: boolean;
  /** 손에 든 화면처럼 좁은지 */
  small: boolean;
  onChartSymbol: (symbol: string) => void;
  onLine: (line: number) => void;
  onHoverLine: (line: number | null) => void;
  activeLine: number | null;
}

/** 전략이 쓰는 종목의 차트. 최근 이틀에 코드를 돌려 보고 그 결과를 봉 위에 그린다 */
export function Charts({
  source, compile, stocks, run, two, small, onChartSymbol, onLine, onHoverLine, activeLine,
}: ChartsProps) {
  const [range] = useState(() => new ViewRange());
  useEffect(() => range.join(), [range]);
  const { preview } = run;

  const [frame, setFrame] = useState<{ of: number; tf: Timeframe } | null>(null);
  const interval = stocks?.interval ?? 1;
  const tf = frame?.of === interval ? frame.tf : timeframeOf(interval); // 코드의 봉이 바뀌면 차트도 그 봉을 따른다

  const moments = useMemo(() => (preview ? momentsOf(preview) : []), [preview]);
  const [at, setAt] = useState<{ of: typeof moments; index: number } | null>(null);
  const index = at?.of === moments ? at.index : moments.length - 1; // 새로 돌리면 마지막 순간부터 본다
  const moment = moments[index] ?? null;

  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const m of moments) map.set(m.symbol, (map.get(m.symbol) ?? 0) + 1);
    return map;
  }, [moments]);
  const slots = slotsOf(stocks?.symbols ?? [], two ? 2 : 1)
    .map((slot) => slot.toSorted((a, b) => Number(counts.has(b.symbol)) - Number(counts.has(a.symbol))));
  /** 자리마다 사용자가 고른 종목. 순간을 넘기면 그 종목으로 바뀐다 */
  const [picked, setPicked] = useState<readonly string[]>([]);
  const shownIn = (slot: (typeof slots)[number]) =>
    (slot.find((s) => picked.includes(s.symbol)) ?? slot.find((s) => s.symbol === moment?.symbol) ?? slot[0]!).symbol;

  function pick(slot: (typeof slots)[number], symbol: string) {
    setPicked((list) => [...list.filter((p) => !slot.some((s) => s.symbol === p)), symbol]);
    const last = moments.findLastIndex((m) => m.symbol === symbol);
    if (last >= 0) setAt({ of: moments, index: last });
  }
  function go(next: number) {
    setAt({ of: moments, index: next });
    setPicked((list) => {
      const own = slots.find((slot) => slot.some((s) => s.symbol === moments[next]!.symbol)) ?? [];
      return list.filter((p) => !own.some((s) => s.symbol === p));
    });
  }

  const lately = useLately();
  const waiting = !preview && (run.busy || (compile.busy && !isBlank(source)));
  const follows = stocks !== null && compile.result !== null && followsChart(compile.result.cards);
  return (
    <div className={styles.charts}>
      <div className={styles.tools}>
        <Select
          label="봉 길이" hideLabel size="s" className={styles.frame} value={tf}
          onChange={(next) => setFrame({ of: interval, tf: next })}
          options={FRAMES.map((value) => ({ value, label: `${TF_LABEL[value]}봉` }))}
        />
        <State {...{ source, compile, run, moments }} />
        {moment && <Steps {...{ moments, index, go }} />}
      </div>
      <div className={styles.panes}>
        {slots.length > 0 ? (
          slots.map((slot, i) => (
            <ChartPane
              key={i} slot={slot} symbol={shownIn(slot)} slim={small || slots.length > 1}
              onSymbol={(symbol) => pick(slot, symbol)} onChartSymbol={follows ? onChartSymbol : undefined}
              {...{ tf, preview, waiting, counts, moment, range, onLine, onHoverLine, activeLine }}
            />
          ))
        ) : compile.error ? (
          <ErrorBox error={compile.error} onRetry={compile.retry} className={styles.empty} />
        ) : (
          compile.result && !compile.stale && (
            <Empty icon="chart" title="오류를 고치면 차트가 나와요" text={`전략이 쓰는 종목의 ${lately} 시세를 여기에 그려요.`} className={styles.empty} />
          )
        )}
      </div>
    </div>
  );
}

interface StateProps extends Pick<ChartsProps, 'source' | 'compile' | 'run'> {
  moments: readonly Moment[];
}
/** 돌려 본 결과를 한 문장으로 */
function State({ source, compile, run, moments }: StateProps) {
  const { preview, busy, error, again } = run;
  const { result, stale } = compile;
  const lately = useLately();
  if (isBlank(source)) return <p className={styles.state}>코드를 쓰면 {lately}에 돌려 봐요</p>;
  if (error)
    return (
      <p role="alert" className={styles.state}>
        <Icon name="warning" size={16} />
        <span className="ellipsis" data-tip={error}>{error}</span>
        <Button size="s" onClick={again}>다시 시도</Button>
      </p>
    );
  const stopped = compile.error ? '서버에 다시 연결되면 돌려 봐요' : result && !result.ok && !stale ? '오류를 고치면 다시 돌려 봐요' : null;
  if (stopped)
    return (
      <p className={styles.state}>
        <Icon name="warning" size={16} />
        <span className="ellipsis">{stopped}</span>
      </p>
    );
  const working = (busy || compile.busy) && <span className={styles.spinner} />;
  if (!preview) return <p className={styles.state}>{working}돌려 보는 중</p>;
  const blocked = preview.orders.filter((o) => o.filled === 0 && o.status === 'rejected');
  return (
    <div className={styles.state}>
      {working}
      <p className="ellipsis" aria-live="polite">
        <span className={styles.when}>{lately} 동안</span> {summary(preview, moments)}
      </p>
      {blocked.length > 0 && <Blocked orders={blocked} />}
    </div>
  );
}

function summary({ orders, symbols, drawings }: Preview, moments: readonly Moment[]): string {
  const deals = orders.filter((o) => o.filled > 0);
  const buys = deals.filter((o) => o.side === 'buy').length;
  if (deals.length) return `매수 ${buys}번, 매도 ${deals.length - buys}번`;
  if (symbols.some((s) => s.role === 'trade')) return '사고판 적이 없어요';
  if (moments.length) return `표시 ${moments.length}번`;
  return drawings.plots.length || drawings.hlines.length ? '선을 그렸어요' : '표시한 곳이 없어요';
}

/** 규칙에 막혀서 내지 못한 주문들과 그 까닭 */
function Blocked({ orders }: { orders: readonly Order[] }) {
  return (
    <Popover
      label="막힌 주문" className={styles.blocked}
      trigger={(p) => <Button {...p} size="s" kind="quiet">막힌 주문 {orders.length}건</Button>}
    >
      <ul>
        {orders.map((o) => (
          <li key={o.id}>
            <span>{mdhm(o.t)} {o.name} {o.side === 'buy' ? '매수' : '매도'}</span>
            <p>{o.note}</p>
          </li>
        ))}
      </ul>
    </Popover>
  );
}

interface StepsProps {
  moments: readonly Moment[];
  index: number;
  go: (index: number) => void;
}
/** 사고판 순간을 차례로 넘겨 본다 */
function Steps({ moments, index, go }: StepsProps) {
  const { t, name } = moments[index]!;
  return (
    <div role="group" aria-label="차트에서 볼 순간" className={styles.steps}>
      <p aria-live="polite">
        <b>{mdhm(t)}</b>
        <span className="ellipsis">{name}</span>
        <small>{index + 1}/{moments.length}</small>
      </p>
      <IconButton icon="chevron-left" size="s" label="앞의 순간" blocked={index === 0} onClick={() => go(index - 1)} />
      <IconButton
        icon="chevron-right" size="s" label="다음 순간" blocked={index === moments.length - 1}
        onClick={() => go(index + 1)}
      />
    </div>
  );
}
