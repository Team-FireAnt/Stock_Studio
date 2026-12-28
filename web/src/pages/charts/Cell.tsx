import { memo } from 'react';
import { useNavigate } from 'react-router';
import type { Timeframe } from '../../api/types';
import { Chart, frameName, isMinutes, kindFor, MINUTES, TF_LABEL, useCandles, type Study } from '../../chart';
import { DrawingLegend } from '../../parts/DrawingLegend';
import { Unopened } from '../../parts/Missing';
import { lastMinutes } from '../../parts/timeframe';
import { useHas, useUnopened } from '../../state/status';
import { pickStock } from '../../state/search';
import { Button, Change, cx, Empty, IconButton, Menu, Price, Skeleton, type MenuItem } from '../../ui';
import { josa } from '../stock/analysis/words';
import { useSize } from '../stock/analysis/useSize';
import { lookOf, put, shownIn, swap, type Cell as CellOf } from './board';
import styles from './Cell.module.css';
import { useCellDrawings } from './overlay';
import { board } from './store';

/** 이보다 작으면 축과 이름표를 줄인 차트를 쓴다(px) */
const ROOMY = { width: 640, height: 320 };
/** 이보다 낮으면 거래량처럼 아래에 붙는 칸을 빼고 봉만 그린다(px) */
const LOW = 170;
const PANES: readonly Study['kind'][] = ['volume', 'rsi', 'macd'];

export interface CellProps {
  /** 왼쪽 위부터 센 자리 */
  at: number;
  cell: CellOf | null;
  sync: string | undefined;
  studies: Study[];
  /** 위 칸을 뺀 지표. 낮은 칸이 함께 쓴다 */
  flat: Study[];
  /** 겹쳐 그릴 코드. 없으면 null */
  source: string | null;
  className?: string;
}

/** 칸 하나. 값이 바뀐 칸만 다시 그린다 */
export const Cell = memo(function Cell({ cell, at, className, ...rest }: CellProps) {
  if (!cell) return <Blank at={at} className={className} />;
  return <Filled {...{ cell, at, className }} {...rest} />;
});

const change = (at: number, next: CellOf | null) => board.set((was) => put(was, at, next));

async function choose(at: number) {
  const stock = await pickStock('차트에 띄울 종목');
  if (!stock) return;
  board.set((was) => put(was, at, { stock, ...lookOf(was, was.cells[at] ?? null) }));
  // 누른 버튼이 빈칸과 함께 사라진다. 초점을 그 자리에 생긴 종목 이름에 둔다
  requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-cell="${at}"] button`)?.focus());
}

const Blank = ({ at, className }: Pick<CellProps, 'at' | 'className'>) => (
  <section aria-label={`${at + 1}번 칸, 비어 있음`} className={cx(styles.cell, styles.blank, className)}>
    <Button icon="plus" onClick={() => void choose(at)}>종목 고르기</Button>
  </section>
);

function Filled({ cell, at, sync, studies, flat, source, className }: CellProps & { cell: CellOf }) {
  const { stock, tf, kind } = cell;
  const { bars, prevClose, live, loading, error, reload, loadOlder } = useCandles(stock.symbol, tf);
  const { drawings, error: undrawn } = useCellDrawings(source, stock.symbol, tf, bars.at(-1)?.[0]);
  const [box, size] = useSize<HTMLDivElement>();
  const compact = !size || size.width < ROOMY.width || size.height < ROOMY.height;
  const low = size !== null && size.height < LOW;

  const price = bars.at(-1)?.[4] ?? null;
  const pct = price !== null && prevClose ? (price / prevClose - 1) * 100 : null;
  const known = useHas('trades');
  const unopened = useUnopened();
  const silent = !loading && !error && bars.length === 0 && (known || tf !== 'tick'); // 체결이 없어 못 그리는 틱은 차트가 말해 준다
  return (
    <section aria-label={`${at + 1}번 칸, ${stock.name}`} data-cell={at} className={cx(styles.cell, className)}>
      <header className={styles.head}>
        <button type="button" className={styles.name} data-tip="종목 바꾸기" onClick={() => void choose(at)}>
          <strong className="ellipsis">{stock.name}</strong>
        </button>
        <span className={styles.price}>
          {price !== null && <><Price value={price} by={pct} flash /><Change pct={pct} /></>}
        </span>
        <Frames name={stock.name} tf={tf} onChange={(next) => change(at, { ...cell, tf: next })} />
        <More at={at} cell={cell} />
      </header>
      <div ref={box} className={styles.chart}>
        {silent && unopened ? <Unopened className={styles.silent} /> : silent ? (
          <Empty
            title="시세가 없는 종목이에요" className={styles.silent}
            action={<Button size="s" onClick={() => void choose(at)}>다른 종목 고르기</Button>}
          />
        ) : (
          <Chart
            symbol={stock.symbol} name={stock.name} hideName studies={low ? flat : studies}
            onNeedOlder={loadOlder} onRetry={reload}
            {...{ tf, kind, bars, prevClose, live, loading, error, sync, drawings, compact }}
          />
        )}
      </div>
      {source !== null && !silent && (
        <div className={styles.legend}>
          {undrawn && !drawings ? <p role="alert">{undrawn}</p>
            : drawings ? <DrawingLegend drawings={drawings} symbol={stock.symbol} />
            : <Skeleton width={140} height={14} />}
        </div>
      )}
    </section>
  );
}

/** 이 칸만의 단위. 칸이 좁아서 도구 줄의 단위를 목록 하나로 펼친다 */
function Frames({ name, tf, onChange }: { name: string; tf: Timeframe; onChange: (tf: Timeframe) => void }) {
  const item = (t: Timeframe): MenuItem => ({
    label: frameName(t), checked: t === tf,
    onSelect: () => {
      if (isMinutes(t)) lastMinutes.set(t);
      onChange(t);
    },
  });
  return (
    <Menu
      label={`${name} 차트 단위`} align="end"
      trigger={(p) => <Button {...p} size="s" kind="quiet" aria-label={`차트 단위: ${frameName(tf)}`}>{TF_LABEL[tf]}</Button>}
      items={[...(['1d', '1w', '1mo', '1y'] as const).map(item), 'line', ...MINUTES.map(item), 'line', item('tick')]}
    />
  );
}

/** 자주 쓰지 않는 것: 모양, 자리 바꾸기, 비우기 */
function More({ at, cell }: { at: number; cell: CellOf }) {
  const navigate = useNavigate();
  const { stock, tf, kind } = cell;
  const line = kindFor(tf, kind) !== 'candle';
  const others = (): MenuItem[] => shownIn(board.get()).flatMap((c, i) => (i === at ? [] : [{
    label: c ? `${josa(c.stock.name, '과', '와')} 자리 바꾸기` : `${i + 1}번 빈칸으로 옮기기`,
    onSelect: () => board.set((was) => swap(was, at, i)),
  }]));
  return (
    <Menu
      label={`${stock.name} 칸`} align="end"
      trigger={(p) => <IconButton {...p} icon="more" size="s" label={`${stock.name} 칸 더 보기`} />}
      items={[
        {
          label: line ? '캔들로 보기' : '선으로 보기', icon: line ? 'candle' : 'line',
          ...(tf === 'tick' && { disabled: true, hint: '틱은 선으로 그려요' }),
          onSelect: () => change(at, { ...cell, kind: line ? 'candle' : 'line' }),
        },
        { label: '종목 화면 열기', icon: 'arrow-right', onSelect: () => void navigate(`/stock/${stock.symbol}`) },
        'line',
        ...others(),
        'line',
        { label: '칸 비우기', icon: 'close', onSelect: () => change(at, null) },
      ]}
    />
  );
}

/** 봉 아래에 따로 칸을 쓰는 지표를 뺀다 */
export const withoutPanes = (studies: Study[]) => studies.filter((s) => !PANES.includes(s.kind));
