import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react';
import type { BarTuple, Drawings, Epoch, Order, Timeframe } from '../api/types';
import { num, won } from '../format';
import { useHas, useUnopened } from '../state/status';
import { Button, cx, Empty, ErrorBox, Icon } from '../ui';
import s from './Chart.module.css';
import { chartLabel, summarize } from './describe';
import { Engine } from './engine';
import { kindFor, type ChartKind } from './frame';
import { attachGestures } from './gestures';
import { Legend } from './Legend';
import { buildModel, filledAt, type Compare } from './model';
import { useStudyLines } from './useStudyLines';
import type { Study } from './studies';
import { barTime, isPeriod } from './time';
import { Toolbar } from './Toolbar';
import { UiStore, useUi } from './ui';

export interface ChartProps {
  /** symbol 이나 tf 가 바뀌면 마지막 봉으로 돌아간다 */
  symbol: string;
  name: string;
  tf: Timeframe;
  /** 오래된 것부터. 실시간으로는 마지막 봉을 바꾸거나 뒤에 붙인 새 배열을 준다 */
  bars: BarTuple[];
  /** 마지막 날의 전일 종가. 점선으로 긋고 등락률의 기준으로 쓴다. 주·월·년 봉은 이것 대신 바로 앞 봉과 견준다 */
  prevClose?: number | null;
  kind?: ChartKind;
  /** 사고판 자리를 선 위의 점(매수 빨강, 매도 파랑)으로 찍는다. 마우스를 올리면 그 주문이 뜬다 */
  dealDots?: boolean;
  /** 마지막 봉이 아직 만들어지는 중. 현재가 아래에 봉이 끝날 때까지 남은 시간을 보여 준다 */
  live?: boolean;
  /** 사용자가 켠 지표 */
  studies?: Study[];
  /** 전략 코드가 그린 것. 이 종목의 것만 그린다 */
  drawings?: Drawings;
  /** 체결된 주문을 매수·매도 표시로 그린다 */
  orders?: Order[];
  /** 함께 볼 퍼센트 선(코스피). 왼쪽에 축을 따로 둔다 */
  compare?: Compare;
  /**
   * 처음에 이 시각부터 마지막 봉까지 모두 보이게 줄인다. 주지 않으면 마지막 봉을 알맞은 크기로 보여 준다. 바뀌면 다시 맞춘다.
   * 다만 없다가 생겼을 때 사용자가 차트를 옮겨 놓았으면 그 자리를 지킨다
   */
  since?: Epoch | null;
  /** since 부터 끝까지가 한 화면에 드는 것보다 더 축소하지 못하게 한다. 백테스트 결과처럼 볼 기간이 정해져 있을 때 쓴다 */
  whole?: boolean;
  /** 이 시각의 봉을 가운데로 옮긴다. 값이 바뀔 때만 옮긴다. focusEnd 를 함께 주면 그때까지가 한 화면에 들 때 그 구간을 가운데에 둔다 */
  focus?: Epoch | null;
  focusEnd?: Epoch | null;
  /** 디버거가 멈춘 시각. 그 뒤의 봉은 흐리게 보인다 */
  cursor?: Epoch | null;
  /** 멈춘 시각 뒤의 봉을 아예 감춘다 */
  hideAfterCursor?: boolean;
  /** 봉을 눌렀을 때. 봉이 시작한 시각을 준다 */
  onPick?: (t: Epoch) => void;
  /** 왼쪽 끝에 가까워져 옛 봉이 필요할 때 */
  onNeedOlder?: () => void;
  /** 정규장의 봉만 받는다. 봉이 없을 때의 말이 달라진다 */
  regular?: boolean;
  /** 이름이 같은 차트끼리 십자선의 시각을 맞추고, tf 까지 같으면 보는 구간도 맞춘다 */
  sync?: string;
  /** 왼쪽에 그리기 도구를 둔다. 그린 것은 종목마다 이 브라우저에 남는다 */
  tools?: boolean;
  /** 패널 안의 작은 차트. 도구 없이 축과 이름표를 줄인다 */
  compact?: boolean;
  /** 종목 이름을 뺀다. 차트 밖에 이미 이름과 가격이 있을 때 쓰고, 작은 차트에서는 이름 줄이 통째로 없어진다 */
  hideName?: boolean;
  /** 가격 칸의 이름표에 지표의 값, 등락, 거래량을 적지 않는다. 같은 값이 화면의 다른 곳에 있을 때 쓴다 */
  briefLegend?: boolean;
  /** 첫 봉을 기다리는 중 */
  loading?: boolean;
  error?: { message: string } | null;
  onRetry?: () => void;
}

/** 봉 차트. 놓인 상자를 가득 채우므로 높이는 상자가 정한다. */
export function Chart(props: ChartProps) {
  const { symbol, name, tf, bars, prevClose, studies, drawings, orders, compare, cursor, hideAfterCursor } = props;
  const { live = false, compact = false, since = null } = props;
  const kind = kindFor(tf, props.kind ?? 'candle');
  const tools = props.tools === true && !compact;
  const host = useRef<HTMLDivElement>(null);
  const legend = useRef<HTMLDivElement>(null);
  const base = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const [ui] = useState(() => new UiStore());
  const [engine, setEngine] = useState<Engine | null>(null);
  const about = useId();

  const lines = useStudyLines(`${symbol} ${tf}`, bars, studies);
  const model = useMemo(
    () => buildModel({ symbol, tf, bars, prevClose, studies, drawings, orders, compare, cursor, hideAfterCursor, lines }),
    [symbol, tf, bars, prevClose, studies, drawings, orders, compare, cursor, hideAfterCursor, lines],
  );

  useLayoutEffect(() => {
    const made = new Engine(host.current!, legend.current!, base.current!, overlay.current!, ui);
    const detach = attachGestures(host.current!, overlay.current!, made);
    setEngine(made);
    return () => {
      detach();
      made.destroy();
    };
  }, [ui]);

  useLayoutEffect(() => {
    engine?.update({ model, kind, dots: props.dealDots, live, compact, tools, since, whole: props.whole, onPick: props.onPick, onNeedOlder: props.onNeedOlder });
  }, [engine, model, kind, props.dealDots, live, compact, tools, since, props.whole, props.onPick, props.onNeedOlder]);

  useLayoutEffect(() => engine?.setSync(props.sync), [engine, props.sync]);

  const { focus = null, focusEnd = null } = props;
  useLayoutEffect(() => {
    if (focus !== null) engine?.show(focus, focusEnd);
  }, [engine, focus, focusEnd]);

  return (
    <div className={s.chart} data-compact={compact || undefined}>
      {tools && <Toolbar symbol={symbol} ui={ui} onTool={(tool) => engine?.pencil.take(tool)} />}
      <div
        ref={host} className={s.stage} tabIndex={0}
        role="application" aria-roledescription="차트" aria-label={chartLabel(model, name)} aria-describedby={about}
      >
        <canvas ref={base} className={s.canvas} />
        <canvas ref={overlay} className={cx(s.canvas, s.overlay)} />
        <Legend ref={legend} ui={ui} model={model} name={name} compact={compact} hideName={props.hideName === true} brief={props.briefLegend === true} />
        {!bars.length && <Notice {...props} />}
        {bars.length > 0 && props.error && <Trouble message={props.error.message} onRetry={props.onRetry} />}
        {engine && <Buttons ui={ui} engine={engine} paused={model.cursor !== null} stage={host} />}
        <DealTip ui={ui} />
        {engine && <TextInput ui={ui} engine={engine} />}
        <p id={about} className="sr-only">{summarize(model)}</p>
        <Spoken ui={ui} />
      </div>
    </div>
  );
}

// ---- 봉이 없을 때 ---------------------------------------------------------------

const WAITING = { title: '아직 봉이 없어요', text: '첫 체결이 들어오면 바로 그려요.' };
/** 시세 서버가 체결 하나하나를 주지 않을 때 */
const NO_TICKS = { title: '틱을 그릴 체결 데이터가 없어요', text: '시세 서버가 체결을 아직 주지 않아요. 다른 단위를 골라 주세요.' };
const NO_BARS = { title: '아직 끝난 봉이 없어요', text: '첫 1분봉이 끝나면 바로 그려요.' };
/** 하루보다 긴 봉은 정규장의 시세로 만든다 */
const NO_DAY = { title: '아직 정규장의 시세가 없어요', text: '첫 1분봉이 끝나는 09:01부터 그려요.' };

const SKELETON = [14, 18, 13, 20, 26, 22, 30, 25, 34, 30, 24, 28, 36, 32, 27, 22, 26, 33, 40, 35, 30, 37, 42, 38];

/** 기다리는 중, 오류, 빈 차트. 차트가 놓일 자리를 그대로 차지해서 봉이 와도 화면이 밀리지 않는다. */
function Notice({ loading, error, onRetry, compact, tf, regular }: ChartProps) {
  const known = useHas('trades');
  const unopened = useUnopened();
  if (error && compact) return <Trouble message={error.message} onRetry={onRetry} />; // 낮은 차트에는 큰 안내가 다 들어가지 않는다
  if (error) return <ErrorBox error={error.message} onRetry={onRetry} className={s.notice} />;
  if (!loading) {
    const why = unopened && (regular || isPeriod(tf)) ? NO_DAY : known ? WAITING : tf === 'tick' ? NO_TICKS : NO_BARS;
    return <Empty {...why} className={s.notice} />;
  }
  return (
    <div className={s.skeleton} role="status" aria-label="봉을 불러오고 있어요">
      {SKELETON.map((height, i) => <i key={i} style={{ height: `${height}%`, bottom: `${height * 0.7}%` }} />)}
    </div>
  );
}

/** 봉은 있는데 다시 읽기에 실패했을 때. 보던 봉은 그대로 두고 한 줄로 알린다. */
function Trouble({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className={s.trouble} role="alert">
      {message}
      {onRetry && <Button size="s" onClick={onRetry}>다시 시도</Button>}
    </div>
  );
}

// ---- 캔버스 위에 뜨는 것 -----------------------------------------------------------

interface ButtonsProps {
  ui: UiStore;
  engine: Engine;
  /** 멈춘 시각이 있는 차트 */
  paused: boolean;
  stage: RefObject<HTMLElement | null>;
}

function Buttons({ ui, engine, paused, stage }: ButtonsProps) {
  const away = useUi(ui, 'away');
  const scaled = useUi(ui, 'scaled');
  const axisW = useUi(ui, 'axisW');
  const axisH = useUi(ui, 'axisH');
  const left = useUi(ui, 'left');
  const priceEnd = useUi(ui, 'tops')[1]; // 아래에 다른 칸이 있을 때 가격 칸이 끝나는 y
  return (
    <>
      {away && (
        <Button
          size="s" className={s.back} data-to={away}
          onClick={() => {
            engine.jumpBack();
            stage.current?.focus({ preventScroll: true }); // 버튼은 사라진다. 이어서 화살표로 봉을 옮길 수 있게 초점을 차트에 둔다
          }}
          style={{ bottom: axisH + 12, ...(away === 'left' ? { left: left + 12 } : { right: axisW + 12 }) }}
        >
          {away === 'left' && <Icon name="chevron-left" size={16} />}
          {paused ? '멈춘 봉으로' : '최신 봉으로'}
          {away === 'right' && <Icon name="chevron-right" size={16} />}
        </Button>
      )}
      {scaled && (
        <Button
          size="s" className={s.auto} style={{ width: axisW - 6, top: priceEnd ? priceEnd - 36 : `calc(100% - ${axisH + 36}px)` }}
          data-tip="가격 축을 보이는 봉에 맞추기" onClick={() => engine.autoScale()}
        >
          자동
        </Button>
      )}
    </>
  );
}

/** 한 봉에 주문이 많을 때 설명에 적는 수 */
const TIP_ORDERS = 3;

function DealTip({ ui }: { ui: UiStore }) {
  const tip = useUi(ui, 'deal');
  const axisW = useUi(ui, 'axisW');
  const box = useRef<HTMLDivElement>(null);
  // 표시와 그 봉을 가리지 않게 오른쪽에 두고, 자리가 없으면 왼쪽에 둔다
  useLayoutEffect(() => {
    const el = box.current;
    const area = el?.parentElement;
    if (!tip || !el || !area) return;
    const gap = Math.max(tip.half + 6, 16);
    const fits = tip.x + gap + el.offsetWidth <= area.clientWidth - axisW - 6;
    const x = Math.max(6, fits ? tip.x + gap : tip.x - gap - el.offsetWidth);
    const y = Math.max(6, Math.min(tip.y - el.offsetHeight / 2, area.clientHeight - el.offsetHeight - 6));
    el.style.transform = `translate(${x}px, ${y}px)`;
  }, [tip, axisW]);
  if (!tip) return null;
  const { orders } = tip.deal;
  const more = orders.length - TIP_ORDERS;
  return (
    <div ref={box} className={s.tip}>
      {orders.slice(0, TIP_ORDERS).map((o) => (
        <div key={o.id}>
          <p className={s.trade}>
            {`${o.side === 'buy' ? '매수' : '매도'} ${num(o.filled)}주`}
            <span>{won(o.avg_price)}</span>
          </p>
          <p className={s.when}>{barTime(filledAt(o), '1m')}</p>
          {o.note && <p>{o.note}</p>}
        </div>
      ))}
      {more > 0 && <div>그 뒤로 {more}건이 더 있어요</div>}
    </div>
  );
}

function TextInput({ ui, engine }: { ui: UiStore; engine: Engine }) {
  const typing = useUi(ui, 'typing');
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (typing) input.current?.focus();
  }, [typing]);
  if (!typing) return null;
  const done = () => engine.pencil.addText(typing.at, input.current!.value);
  return (
    <input
      ref={input} className={s.text} style={{ left: typing.point.x, top: typing.point.y - 16 }}
      maxLength={60} placeholder="글자를 쓰고 Enter" aria-label="차트에 넣을 글자"
      onBlur={done}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing) return; // 한글을 조합하는 중의 Enter 는 글자를 확정하는 것이다
        if (e.key === 'Enter') done();
        if (e.key === 'Escape') engine.pencil.take('cursor');
      }}
    />
  );
}

/** 키보드로 십자선을 옮기면 그 봉을 소리로 읽어 준다. */
const Spoken = ({ ui }: { ui: UiStore }) => <p className="sr-only" aria-live="polite">{useUi(ui, 'spoken')}</p>;
